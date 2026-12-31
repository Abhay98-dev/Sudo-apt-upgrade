import { useTranslation } from "react-i18next";
import { useEffect, useRef, useState } from "react";

export function useLocationFix() {
  const { t } = useTranslation();
  const cancel = useRef<() => void>(() => {});
  const [locating, setLocating] = useState(false);
  const [notice, setNotice] = useState("");
  useEffect(() => () => cancel.current(), []);

  function stop() {
    cancel.current();
    setLocating(false);
    setNotice("");
  }

  function locate(onFix: (coords: GeolocationCoordinates) => void) {
    stop();
    if (!navigator.geolocation || !window.isSecureContext) {
      setNotice(
        t(
          "Location requires HTTPS or localhost. Select a point on the map instead.",
        ),
      );
      return;
    }
    setLocating(true);
    let active = true;
    let best = Infinity;
    const timer = window.setTimeout(() => fail(), 16000);
    cancel.current = () => {
      active = false;
      window.clearTimeout(timer);
      if (watch !== undefined) navigator.geolocation.clearWatch(watch);
    };
    function fail(code?: number) {
      if (!active) return;
      stop();
      setNotice(
        code === 1
          ? t(
              "Location access blocked. Allow location in site settings, then retry or place the pin manually.",
            )
          : Number.isFinite(best)
            ? t(
                "Device accuracy was only ±{{meters}} m. Pin unchanged. Try a GPS-enabled phone or choose the incident on the map.",
                { meters: Math.round(best) },
              )
            : t(
                "Location unavailable. Enable precise location or place the pin on the map.",
              ),
      );
    }
    const watch = navigator.geolocation.watchPosition(
      ({ coords }) => {
        if (!active) return;
        if (!Number.isFinite(coords.accuracy) || coords.accuracy < 0) return;
        best = Math.min(best, coords.accuracy);
        if (coords.accuracy > 100) {
          setNotice(
            t(
              "Approximate location (±{{meters}} m). Waiting for a more accurate reading…",
              { meters: Math.round(best) },
            ),
          );
          return;
        }
        stop();
        onFix(coords);
      },
      (error) => fail(error.code),
      { enableHighAccuracy: true, maximumAge: 0, timeout: 15000 },
    );
  }
  return { locate, stop, locating, notice };
}
