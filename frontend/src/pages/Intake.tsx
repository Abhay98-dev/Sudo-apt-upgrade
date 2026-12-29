import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { PageHeader, ErrorState, Skeleton } from "../components/Shared";
import { plain } from "../services/format";
import { Button } from "../components/ui/button";
import {
  api,
  useData,
  upload,
  cache,
  Refused,
  type Detail,
} from "../services/api";
import {
  forget,
  load,
  save,
  type Fields,
  type Send,
} from "../services/pending";
import { useLocationFix } from "../components/useLocationFix";
import { Mic, MapPin, Camera, Trash2, ShieldCheck } from "lucide-react";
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
export default function Intake({ uid }: { uid: string }) {
  // Clearing a draft starts a new form, so no field, photo or recording is left.
  const [form, renew] = useState({ round: 0, notice: "" });
  return (
    <ReportForm
      key={form.round}
      uid={uid}
      notice={form.notice}
      onClear={(notice) => {
        forget(uid);
        renew(({ round }) => ({ round: round + 1, notice }));
      }}
    />
  );
}
function ReportForm({
  uid,
  notice,
  onClear,
}: {
  uid: string;
  notice: string;
  onClear: (notice: string) => void;
}) {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const [kept] = useState(() => load(uid));
  const {
    register,
    handleSubmit,
    getValues,
    setValue,
    watch,
    formState: { errors },
  } = useForm<z.infer<typeof schema>>({
    resolver: zodResolver(schema),
    defaultValues: {
      text: kept?.text || "",
      asset: kept?.asset || "",
      sensitive: false,
    },
  });
  const fix = useLocationFix();
  // A restored pin is shown on the map, but the citizen confirms it again.
  const [manual, setManual] = useState(kept?.point?.map(String) || ["", ""]);
  const [placed, place] = useState(!!kept?.point);
  const [point, setPoint] = useState<Coordinates>(kept?.point || [22.5, 79]),
    [gps, setGPS] = useState<number>(),
    [center, setCenter] = useState<Coordinates>(point),
    [map, toggle] = useState(!!kept?.point),
    [confirmed, confirm] = useState(false),
    [address, landmark] = useState(kept?.landmark || "");
  const [attachments, setFiles] = useState<string[]>([]),
    [recording, setRecording] = useState(false),
    [voice, setVoice] = useState(""),
    [consent, allow] = useState(false),
    [verified, verify] = useState(false);
  const [message, show] = useState(
      notice ||
        (kept && !kept.send
          ? "Your saved draft is back. Check it, confirm the map pin, and add photos, voice and AI consent again."
          : ""),
    ),
    [busy, wait] = useState(false);
  // The exact request whose answer never arrived. It may already have been
  // registered, so the form stays locked and only this same request is repeated.
  const [pending, hold] = useState(kept?.send),
    [failed, fail] = useState(!!kept?.send);
  // The form as it was when the review request was lost.
  const [lost, lose] = useState("");
  const [device, keep] = useState<"" | "saved" | "private" | "unsure">(
    kept ? "saved" : "",
  );
  const screened = useRef("");
  const privateNow = useRef(false);
  const clip = useRef<Blob | null>(null);
  const uploaded = useRef("");
  const [transcribed, setTranscribed] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [sent, setSent] = useState(false);
  const fileCount = attachments.length + Number(!!voice);
  const micRequest = useRef(0);
  const mic = useRef<MediaRecorder | null>(null),
    attempt = useRef({ key: crypto.randomUUID(), payload: "" });
  const catalog =
    useData<
      { code: string; name: string; talukas: string[]; protected: boolean }[]
    >("catalog");
  const [category, pick] = useState(kept?.category || ""),
    [taluka, area] = useState(kept?.taluka || ""),
    [affected, count] = useState(kept?.affected || "");
  type Draft = {
    id: string;
    version: number;
    analysis: {
      language: string;
      category: string | null;
      taluka: string | null;
      question: string;
      sensitive: boolean;
      identity_hidden: boolean;
      normalized: string;
      conflict: boolean;
      severity: string;
      affected?: number;
      urgency?: string;
      method: string;
    };
  };
  const [draft, preview] = useState<Draft & { snapshot: string }>();
  const sensitive =
    watch("sensitive") ||
    catalog.data?.find((c) => c.code === category)?.protected ||
    draft?.analysis.sensitive ||
    draft?.analysis.identity_hidden;
  useEffect(() => {
    privateNow.current = !!sensitive;
  }, [sensitive]);
  const [assist, setAssist] = useState(false);
  const official = !!catalog.data?.length;
  const snapshot = JSON.stringify([
    assist,
    watch(),
    category,
    taluka,
    affected,
    point,
    map,
    address,
    gps,
    verified,
    voice,
    attachments,
    i18n.language,
  ]);
  const current = draft?.snapshot === snapshot ? draft : undefined;
  const fields: Fields = {
    text: watch("text"),
    asset: watch("asset"),
    category,
    taluka,
    affected,
    landmark: address,
    point: map && placed ? point : null,
  };
  const written = JSON.stringify(fields);
  // Keep an unfinished report on this device, but only after the service has
  // checked these exact words. When the check cannot run, nothing is saved.
  useEffect(() => {
    if (pending) return;
    const report: Fields = JSON.parse(written);
    if (sensitive || report.text.trim().length < 5) {
      screened.current = "";
      forget(uid);
      keep(sensitive ? "private" : "");
      return;
    }
    if (screened.current === written) return;
    let live = true;
    const timer = setTimeout(async () => {
      let state: "" | "saved" | "private" | "unsure" = "";
      try {
        const result = await api<{ private: boolean; unsure: boolean }>(
          "drafts/screen",
          {
            text: report.text,
            details: report.asset + "\n" + report.landmark,
            category: report.category || null,
          },
        );
        if (!live) return;
        if (result.private || result.unsure) {
          screened.current = "";
          forget(uid);
          state = result.private ? "private" : "unsure";
        } else {
          screened.current = written;
          if (save(uid, report)) state = "saved";
        }
      } catch {
        // Unchecked words stay in this page only.
      }
      if (live) keep(state);
    }, 1500);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [written, sensitive, pending, uid]);
  useEffect(
    () => () => {
      micRequest.current++;
      clip.current = null;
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
    if (pending) return;
    fix.stop();
    place(true);
    setManual(pos.map(String));
    setPoint(pos);
    setGPS(undefined);
    confirm(false);
  }
  function removeVoice() {
    clip.current = null;
    uploaded.current = "";
    setVoice("");
    setSent(false);
    setTranscribing(false);
    allow(false);
    verify(false);
    setTranscribed(false);
    wait(false);
    show(
      sent
        ? "Recording detached. Check the report text before submitting. Audio already sent cannot be recalled."
        : "",
    );
  }
  async function send(file: Blob) {
    if (file.size > 8000000 || fileCount >= 4) {
      show("Up to four files, 8 MB each.");
      return;
    }
    wait(true);
    show("Uploading…");
    try {
      const id = await upload(file);
      setFiles((old) => [...old, id]);
      show("");
    } catch (e) {
      show(String(e));
    } finally {
      wait(false);
    }
  }
  async function transcribe() {
    const file = clip.current;
    if (
      !file ||
      !consent ||
      sensitive ||
      privateNow.current ||
      busy ||
      uploaded.current
    )
      return;
    wait(true);
    setSent(true);
    setTranscribing(true);
    show("Transcribing…");
    try {
      const id = await upload(file, true);
      if (file !== clip.current) return;
      uploaded.current = id;
      for (let i = 0; i < 12; i++) {
        await new Promise((done) => setTimeout(done, 2500));
        if (file !== clip.current || privateNow.current) return;
        const { transcript } = await api<{ transcript: string }>(
          "uploads/" + id,
        );
        if (file !== clip.current || privateNow.current) return;
        if (transcript) {
          const existing = getValues("text").trim();
          setValue(
            "text",
            existing ? existing + "\n" + transcript : transcript,
          );
          verify(false);
          setTranscribed(true);
          show("");
          return;
        }
      }
      show("Transcript unavailable. Type your report to continue.");
    } catch (e) {
      if (file === clip.current) {
        if (!uploaded.current) setSent(false);
        show(String(e));
      }
    } finally {
      if (file === clip.current) {
        setTranscribing(false);
        wait(false);
        if (privateNow.current) show("");
      }
    }
  }
  async function record() {
    if (recording) {
      mic.current?.stop();
      return;
    }
    const request = ++micRequest.current;
    let stream: MediaStream | undefined;
    wait(true);
    try {
      if (!MediaRecorder.isTypeSupported("audio/webm;codecs=opus"))
        throw Error("Unsupported recording");
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (request !== micRequest.current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      const media = new MediaRecorder(stream, {
        mimeType: "audio/webm;codecs=opus",
        audioBitsPerSecond: 64000,
      });
      mic.current = media;
      media.ondataavailable = (e) => {
        if (!e.data.size) {
          show("Empty recording. Please try again.");
          return;
        }
        clip.current = e.data;
        show("");
        setVoice(URL.createObjectURL(e.data));
      };
      media.onstop = () => {
        media.stream.getTracks().forEach((track) => track.stop());
        setRecording(false);
      };
      media.start();
      setRecording(true);
      setTimeout(() => {
        if (media.state === "recording") media.stop();
      }, 90000);
    } catch {
      stream?.getTracks().forEach((track) => track.stop());
      show("Microphone unavailable. You can still type your report.");
    } finally {
      wait(false);
    }
  }
  async function deliver(request: Send) {
    wait(true);
    try {
      const g = await api<Detail>(request.path, request.body, request.key);
      forget(uid);
      // Confirmation returned a receipt. Do not make the user wait for the
      // subsequent detail request or refresh unrelated profile/catalog data.
      navigate("/case/" + g.id, { state: { submitted: g.tracking_id } });
      void cache.invalidateQueries({
        predicate: ({ queryKey }) =>
          /^(grievances\/me|notifications)(\?|$)/.test(String(queryKey[0])),
      });
    } catch (e) {
      if (e instanceof Refused) {
        // Nothing was registered. Keep the words, but never repeat this request.
        const old = load(uid);
        if (old) save(uid, { ...old, send: undefined });
        hold(undefined);
        fail(false);
        show(String(e));
      } else {
        fail(true);
        show("");
      }
    } finally {
      wait(false);
    }
  }
  const submit = handleSubmit(async (data) => {
    if (busy || recording || (voice && !verified)) return;
    if (map && (!confirmed || !placed || fix.locating)) {
      show(t("Confirm pin"));
      return;
    }
    wait(true);
    if (clip.current && !uploaded.current) {
      try {
        uploaded.current = await upload(clip.current);
        setSent(true);
      } catch (e) {
        show(String(e));
        wait(false);
        return;
      }
    }
    const payload = {
      ...data,
      asset: data.asset || null,
      language_hint: i18n.language,
      attachment_ids: uploaded.current
        ? [...attachments, uploaded.current]
        : attachments,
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
      if (official && !current) {
        const review = (old?: Draft) =>
          api<Draft>("drafts", {
            // A new draft must stay as private as the one it replaces.
            report:
              draft && !old && sensitive
                ? { ...payload, sensitive: true }
                : payload,
            allow_ai: assist && !sensitive,
            category: category || null,
            taluka: taluka || null,
            affected: affected ? Number(affected) : null,
            draft_id: old?.id,
            version: old?.version,
          });
        const d = await review(draft).catch((e) => {
          // The lost request may have updated the draft, which makes our copy old.
          if (lost && draft && e instanceof Refused && /stale/i.test(e.message))
            return review();
          throw e;
        });
        preview({ ...d, snapshot });
        lose("");
        show("");
        return;
      }
    } catch (e) {
      const refused = e instanceof Refused;
      lose(refused ? "" : snapshot);
      show(refused ? String(e) : "");
      return;
    } finally {
      wait(false);
    }
    const request: Send = current
      ? {
          path: "drafts/" + current.id + "/confirm",
          body: { confirmed: true, version: current.version },
        }
      : { path: "grievances", body: payload, key: attempt.current.key };
    // Store the request before sending it, so a closed page cannot lose it. If it
    // may not be stored, remove the draft too: resuming it could register twice.
    if (!sensitive && screened.current === written)
      keep(save(uid, { ...fields, send: request }) ? "saved" : "");
    else {
      forget(uid);
      keep(sensitive ? "private" : "");
    }
    hold(request);
    await deliver(request);
  });
  const waiting = !!lost && lost === snapshot && !current;
  const again = useRef(() => {});
  useEffect(() => {
    again.current = () => {
      if (busy || !navigator.onLine) return;
      if (pending) void deliver(pending);
      else if (waiting) void submit();
    };
  });
  useEffect(() => {
    if (!pending && !waiting) return;
    const retry = () => again.current();
    // A report restored from this device is sent at once.
    if (pending) retry();
    window.addEventListener("online", retry);
    const timer = setInterval(retry, 20000);
    return () => {
      window.removeEventListener("online", retry);
      clearInterval(timer);
    };
  }, [pending, waiting]);
  return (
    <>
      <PageHeader
        title={t("New report")}
        subtitle={t("Check your report before registration")}
      />
      {catalog.isLoading && <Skeleton />}
      <form className="panel stack intake-form" onSubmit={submit}>
        <fieldset className="stack" disabled={!!pending}>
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
          {errors.text && (
            <p role="alert">{t("Enter 5 to 5000 characters.")}</p>
          )}
          <div className="hint">
            <label className="actions">
              <ShieldCheck size={18} />
              <input type="checkbox" {...register("sensitive")} />{" "}
              {t("Restricted handling")}
            </label>
            <p>
              {t(
                "For sensitive issues. Only cleared staff can handle the case. External voice transcription is disabled.",
              )}
            </p>
          </div>
          {official && (
            <>
              <label>
                {t("Service")}
                <select
                  aria-label={t("Service")}
                  value={category}
                  onChange={(e) => pick(e.target.value)}
                >
                  <option value="">{t("Identify from description")}</option>
                  {catalog.data?.map((c) => (
                    <option key={c.code} value={c.code}>
                      {t(c.name)}
                    </option>
                  ))}
                </select>
              </label>
              {!category && !sensitive && (
                <label>
                  <input
                    type="checkbox"
                    checked={assist}
                    onChange={(e) => setAssist(e.target.checked)}
                  />{" "}
                  {t(
                    "Allow an external AI service to suggest a category from masked text if needed. Omit personal details.",
                  )}
                </label>
              )}
              <label>
                {t("Taluka")}
                <select
                  aria-label={t("Taluka")}
                  value={taluka}
                  onChange={(e) => area(e.target.value)}
                >
                  <option value="">{t("Unsure")}</option>
                  {Array.from(new Set(catalog.data?.flatMap((c) => c.talukas)))
                    .sort()
                    .map((a) => (
                      <option key={a}>{a}</option>
                    ))}
                </select>
              </label>
              <label>
                {t("People affected, if known")}
                <input
                  type="number"
                  min="1"
                  max="10000000"
                  value={affected}
                  onChange={(e) => count(e.target.value)}
                />
              </label>
            </>
          )}
          <h3>{t("Evidence and location")}</h3>
          <div className="actions">
            <Button
              type="button"
              variant="outline"
              disabled={busy || !!voice || (!recording && fileCount >= 4)}
              onClick={record}
            >
              <Mic size={17} />
              {t(recording ? "Stop" : "Record voice")}
            </Button>
            <label className="pick">
              <Camera size={17} />
              {t("Add photos")} ({fileCount}/4)
              <input
                className="sr-only"
                type="file"
                accept="image/jpeg,image/png"
                disabled={busy || recording || fileCount >= 4}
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
              onClick={() => {
                fix.stop();
                toggle(!map);
              }}
            >
              <MapPin size={17} />
              {t("Add location")}
            </Button>
          </div>
          {voice && (
            <section className="hint stack">
              <div className="actions">
                <audio src={voice} controls />
                <Button
                  type="button"
                  variant="outline"
                  disabled={busy && !transcribing}
                  onClick={removeVoice}
                >
                  <Trash2 size={16} />
                  {t("Remove recording")}
                </Button>
              </div>
              {!sent && (
                <p>
                  {t(
                    "Preview only. Audio uploads when you transcribe or submit for review.",
                  )}
                </p>
              )}
              {!sensitive && !sent && (
                <>
                  <label>
                    <input
                      type="checkbox"
                      disabled={busy}
                      checked={consent}
                      onChange={(e) => allow(e.target.checked)}
                    />{" "}
                    {t(
                      "Allow an external speech service to convert this demo recording to text.",
                    )}
                  </label>
                  {consent && (
                    <Button type="button" disabled={busy} onClick={transcribe}>
                      {t("Transcribe recording")}
                    </Button>
                  )}
                </>
              )}
              <label>
                <input
                  type="checkbox"
                  checked={verified}
                  disabled={busy}
                  onChange={(e) => verify(e.target.checked)}
                />{" "}
                {t(
                  transcribed
                    ? "Confirm transcript"
                    : "Attach this recording to my report",
                )}
              </label>
            </section>
          )}
          {map && (
            <>
              {sensitive && (
                <p>
                  {t(
                    "External map tiles are hidden for protected reports. Use coordinates or a landmark.",
                  )}
                </p>
              )}
              <p className="hint">
                {t(
                  "Choose the incident location on the map or use your device. Check the pin before confirming.",
                )}
              </p>
              <MapContainer
                key={center.join()}
                center={center}
                zoom={placed ? 16 : 4}
              >
                {!sensitive && (
                  <TileLayer
                    attribution="© OpenStreetMap contributors"
                    url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
                  />
                )}
                <MapClick onMove={move} />
                {placed && (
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
                )}
              </MapContainer>
              <div className="actions">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => {
                    if (fix.locating) {
                      fix.stop();
                      return;
                    }
                    confirm(false);
                    fix.locate((coords) => {
                      const pos: Coordinates = [
                        coords.latitude,
                        coords.longitude,
                      ];
                      move(pos);
                      setCenter(pos);
                      setGPS(coords.accuracy);
                    });
                  }}
                >
                  {t(
                    fix.locating ? "Cancel location search" : "Use my location",
                  )}
                </Button>
                {manual.map((x, i) => (
                  <input
                    key={i}
                    aria-label={t(i ? "Longitude" : "Latitude")}
                    type="number"
                    step="any"
                    placeholder={t(i ? "Longitude" : "Latitude")}
                    value={x}
                    min={i ? -180 : -90}
                    max={i ? 180 : 90}
                    onChange={(e) => {
                      fix.stop();
                      const fields = [...manual];
                      fields[i] = e.target.value;
                      setManual(fields);
                      confirm(false);
                      setGPS(undefined);
                      if (
                        fields.some((x) => !x) ||
                        Math.abs(Number(fields[0])) > 90 ||
                        Math.abs(Number(fields[1])) > 180
                      ) {
                        place(false);
                        return;
                      }
                      const p: Coordinates = [
                        Number(fields[0]),
                        Number(fields[1]),
                      ];
                      place(true);
                      setPoint(p);
                      setCenter(p);
                    }}
                  />
                ))}{" "}
                {gps !== undefined && "± " + Math.round(gps) + " m"}
              </div>
              {fix.notice && (
                <p role="status" className="hint warn">
                  {fix.notice}
                </p>
              )}
              <input
                value={address}
                aria-label={t("Nearby landmark")}
                placeholder={t("Nearby landmark")}
                onChange={(e) => landmark(e.target.value)}
              />
              <input
                {...register("asset")}
                aria-label={t("Asset number, if known")}
                placeholder={t("Asset number, if known")}
              />
              <label>
                <input
                  type="checkbox"
                  disabled={!placed || fix.locating}
                  checked={confirmed}
                  onChange={(e) => confirm(e.target.checked)}
                />{" "}
                {t("Confirm pin")}
              </label>
            </>
          )}
          {catalog.error && <ErrorState retry={catalog.refetch} />}
          {current && (
            <section role="status" className="stack">
              <h3>{t("Check your report before registration")}</h3>
              <p>{watch("text")}</p>
              {current.analysis.affected && (
                <p>
                  {t("People affected")} · {current.analysis.affected}
                </p>
              )}
              {current.analysis.urgency && <p>{t("Urgent")}</p>}
              <p>
                {t(
                  catalog.data?.find(
                    (c) => c.code === current.analysis.category,
                  )?.name || "Service needs review",
                )}{" "}
                · {current.analysis.taluka || t("Unknown taluka")} ·{" "}
                {current.analysis.severity && plain(current.analysis.severity)}
              </p>
              {!current.analysis.category && !sensitive && (
                <p className="hint warn">
                  {t(
                    "Choose a service above to help route your report. If you submit without one, a reviewer will need to ask for clarification and your details will stay hidden.",
                  )}
                </p>
              )}
              <p>
                {sensitive
                  ? t("Protected report")
                  : t(
                      "Routine reports may use masked text for external similarity search after confirmation.",
                    )}
              </p>
              {current.analysis.question && (
                <strong>
                  {current.analysis.question}{" "}
                  {t("Update the fields above or confirm for human review.")}
                </strong>
              )}
              {current.analysis.conflict && (
                <p>{t("Service mismatch flagged for review.")}</p>
              )}
            </section>
          )}
          {message && <p role="status">{t(message)}</p>}
          <Button
            type="submit"
            disabled={
              !catalog.data ||
              busy ||
              fix.locating ||
              recording ||
              (!!voice && !verified)
            }
          >
            {official
              ? current
                ? t("Confirm and register")
                : t("Review draft")
              : t("Submit report")}
          </Button>
        </fieldset>
        {((pending && failed) || waiting) && (
          <p role="status" className="hint warn">
            {t(
              waiting
                ? "The connection was lost. We will ask for the review again automatically."
                : device === "saved"
                  ? "Your report is waiting for a connection. It is saved on this device, will be sent again automatically, and will be registered only once."
                  : "Your report is waiting for a connection. Keep this page open: it is not saved on this device. It will be sent again automatically and registered only once.",
            )}
          </p>
        )}
        {!pending && device && (
          <p className="hint">
            {t(
              device === "saved"
                ? "Draft saved on this device for 7 days. Photos, voice and AI consent are not saved. On a shared phone, clear it before you leave."
                : device === "private"
                  ? "Private reports are not saved on this device."
                  : "Not saved on this device yet. Choose a service to save this draft.",
            )}
          </p>
        )}
        {(pending || fields.text) && (
          <div className="actions">
            {((pending && failed) || waiting) && (
              <Button
                type="button"
                variant="outline"
                disabled={busy}
                onClick={() => again.current()}
              >
                {t("Send now")}
              </Button>
            )}
            <Button
              type="button"
              variant="outline"
              disabled={busy}
              onClick={() =>
                onClear(
                  pending
                    ? "Draft cleared. That report may already be registered. Check My reports before you write it again."
                    : "Draft cleared from this device.",
                )
              }
            >
              {t("Clear draft")}
            </Button>
          </div>
        )}
      </form>
    </>
  );
}
