import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Button } from "../components/ui/button";
import { api, upload, cache, type Detail } from "../services/api";
import { Mic, MapPin, Camera } from "lucide-react";
import { MapContainer, TileLayer, Marker, useMapEvents } from "react-leaflet";
import L from "leaflet";

const schema = z.object({
  text: z.string().trim().min(5).max(5000),
  sensitive: z.boolean(),
  asset: z.string().max(80),
});
type Coordinates = [number, number];
const icon = L.divIcon({
  html: "<b class='pin'></b>",
  className: "spot",
  iconSize: [22, 22],
});
function MapClick({ onMove }: { onMove: (x: Coordinates) => void }) {
  const map = useMapEvents({
    click: (e) => onMove([e.latlng.lat, e.latlng.lng]),
  });
  useEffect(() => {
    map.invalidateSize();
  }, [map]);
  return null;
}
export default function Intake() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const {
    register,
    handleSubmit,
    setValue,
    watch,
    formState: { errors },
  } = useForm<z.infer<typeof schema>>({
    resolver: zodResolver(schema),
    defaultValues: { text: "", asset: "", sensitive: false },
  });
  const [point, setPoint] = useState<Coordinates>([18.5204, 73.8567]),
    [gps, setGPS] = useState<number>(),
    [center, setCenter] = useState<Coordinates>(point),
    [map, toggle] = useState(false),
    [confirmed, confirm] = useState(false),
    [address, landmark] = useState("");
  const [attachments, setFiles] = useState<string[]>([]),
    [recording, setRecording] = useState(false),
    [voice, setVoice] = useState(""),
    [consent, allow] = useState(false),
    [verified, verify] = useState(false);
  const [message, show] = useState(""),
    [busy, wait] = useState(false);
  const mic = useRef<MediaRecorder | null>(null),
    attempt = useRef({ key: crypto.randomUUID(), payload: "" });
  const sensitive = watch("sensitive");
  useEffect(
    () => () => {
      if (mic.current) mic.current.ondataavailable = null;
      mic.current?.stream.getTracks().forEach((track) => track.stop());
    },
    [],
  );
  useEffect(
    () => () => {
      if (voice) URL.revokeObjectURL(voice);
    },
    [voice],
  );
  function move(pos: Coordinates) {
    setPoint(pos);
    setGPS(undefined);
    confirm(false);
  }
  async function send(file: Blob, audio = false) {
    if (file.size > 8000000 || attachments.length >= 4) {
      show("Up to four files, 8 MB each.");
      return;
    }
    wait(true);
    show("Uploading…");
    try {
      const id = await upload(file, audio && consent && !sensitive);
      setFiles((old) => [...old, id]);
      show("");
      if (audio && consent && !sensitive) {
        show("Transcribing…");
        for (let i = 0; i < 12; i++) {
          await new Promise((done) => setTimeout(done, 2500));
          const { transcript } = await api<{ transcript: string }>(
            "uploads/" + id,
          );
          if (transcript) {
            setValue("text", transcript);
            verify(false);
            show("");
            return;
          }
        }
        show("Transcript unavailable. Type your report to continue.");
      }
    } catch (e) {
      show(String(e));
      if (audio) setVoice("");
    } finally {
      wait(false);
    }
  }
  async function record() {
    if (recording) {
      mic.current?.stop();
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const media = new MediaRecorder(stream, {
        mimeType: "audio/webm;codecs=opus",
        audioBitsPerSecond: 64000,
      });
      mic.current = media;
      media.ondataavailable = (e) => {
        setVoice(URL.createObjectURL(e.data));
        send(e.data, true);
      };
      media.onstop = () => {
        stream.getTracks().forEach((track) => track.stop());
        setRecording(false);
      };
      media.start();
      setRecording(true);
      setTimeout(() => {
        if (media.state === "recording") media.stop();
      }, 90000);
    } catch {
      show("Microphone unavailable. You can still type your report.");
    }
  }
  const submit = handleSubmit(async (data) => {
    if (map && !confirmed) {
      show(t("Confirm pin"));
      return;
    }
    wait(true);
    const payload = {
      ...data,
      asset: data.asset || null,
      language_hint: i18n.language,
      attachment_ids: attachments,
      transcript_confirmed: verified,
      incident_location: map
        ? {
            latitude: point[0],
            longitude: point[1],
            accuracy_meters: gps,
            source: gps === undefined ? "MANUAL" : "GPS_CONFIRMED",
            address,
            confirmed_by_user: true,
          }
        : null,
    };
    const serialized = JSON.stringify(payload);
    if (serialized !== attempt.current.payload)
      attempt.current = { key: crypto.randomUUID(), payload: serialized };
    try {
      const g = await api<Detail>("grievances", payload, attempt.current.key);
      cache.invalidateQueries();
      navigate("/case/" + g.id, { state: { submitted: true } });
    } catch (e) {
      show(String(e));
    } finally {
      wait(false);
    }
  });
  return (
    <>
      <h2>{t("New report")}</h2>
      <form className="panel stack" onSubmit={submit}>
        <label>
          {t("Describe the issue")}
          <textarea
            {...register("text")}
            rows={6}
            maxLength={5000}
            placeholder={t(
              "What happened? Include a nearby landmark if relevant.",
            )}
          />
        </label>
        {errors.text && <p role="alert">5–5000</p>}
        <label>
          <input type="checkbox" {...register("sensitive")} />{" "}
          {t("Restricted handling")}
        </label>
        {!sensitive && (
          <label>
            <input
              type="checkbox"
              checked={consent}
              onChange={(e) => allow(e.target.checked)}
            />{" "}
            {t("I agree to send this synthetic recording for transcription.")}
          </label>
        )}
        <div className="actions">
          <Button
            type="button"
            variant="outline"
            disabled={busy || !!voice || attachments.length >= 4}
            onClick={record}
          >
            <Mic size={17} />
            {t(recording ? "Stop" : "Record voice")}
          </Button>
          <label className="pick">
            <Camera size={17} />
            {t("Add photos")} ({attachments.length}/4)
            <input
              className="sr-only"
              type="file"
              accept="image/jpeg,image/png"
              disabled={busy || attachments.length >= 4}
              onChange={(e) => {
                if (e.target.files?.[0]) send(e.target.files[0]);
                e.target.value = "";
              }}
            />
          </label>
          <Button
            type="button"
            variant="outline"
            aria-pressed={map}
            onClick={() => toggle(!map)}
          >
            <MapPin size={17} />
            {t("Add location")}
          </Button>
        </div>
        {voice && (
          <>
            <audio src={voice} controls />
            <label>
              <input
                type="checkbox"
                checked={verified}
                onChange={(e) => verify(e.target.checked)}
              />{" "}
              {t("Confirm transcript")}
            </label>
          </>
        )}
        {map && (
          <>
            <MapContainer key={center.join()} center={center} zoom={16}>
              <TileLayer
                attribution="© OpenStreetMap contributors"
                url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
              />
              <MapClick onMove={move} />
              <Marker
                icon={icon}
                position={point}
                draggable
                eventHandlers={{
                  dragend: (e) => {
                    const p = e.target.getLatLng();
                    move([p.lat, p.lng]);
                  },
                }}
              />
            </MapContainer>
            <div className="actions">
              <Button
                type="button"
                variant="outline"
                onClick={() =>
                  navigator.geolocation.getCurrentPosition(
                    (p) => {
                      const position: Coordinates = [
                        p.coords.latitude,
                        p.coords.longitude,
                      ];
                      move(position);
                      setCenter(position);
                      setGPS(p.coords.accuracy);
                    },
                    () => show("Select a location on the map."),
                  )
                }
              >
                {t("Use my location")}
              </Button>
              {point.map((x, i) => (
                <input
                  key={i}
                  aria-label={i ? "Longitude" : "Latitude"}
                  type="number"
                  step="any"
                  value={x}
                  min={i ? -180 : -90}
                  max={i ? 180 : 90}
                  onChange={(e) => {
                    const p: Coordinates = [...point];
                    p[i] = Number(e.target.value);
                    move(p);
                    setCenter(p);
                  }}
                />
              ))}{" "}
              {gps && "± " + Math.round(gps) + " m"}
            </div>
            <input
              value={address}
              placeholder={t("Nearby landmark")}
              onChange={(e) => landmark(e.target.value)}
            />
            <input
              {...register("asset")}
              placeholder={t("Asset number, if known")}
            />
            <label>
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(e) => confirm(e.target.checked)}
              />{" "}
              {t("Confirm pin")}
            </label>
          </>
        )}
        {message && <p role="status">{message}</p>}
        <Button disabled={busy || recording || (!!voice && !verified)}>
          {t("Submit report")}
        </Button>
      </form>
    </>
  );
}
