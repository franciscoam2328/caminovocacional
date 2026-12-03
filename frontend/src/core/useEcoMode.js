"use client";
import { useState, useEffect } from "react";

/**
 * Hook de Software Verde: detecta condiciones de ahorro de energía o datos
 * (Save-Data, prefers-reduced-motion o batería <= 20% sin cargar) para reducir
 * animaciones y efectos visuales pesados automáticamente.
 */
export function useEcoMode() {
  const [ecoState, setEcoState] = useState({ isEcoMode: false, ecoReason: null });

  useEffect(() => {
    if (typeof window === "undefined") return;

    let batteryObj = null;
    const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");

    const evaluateEco = () => {
      const saveData = Boolean(navigator.connection && navigator.connection.saveData);
      const reducedMotion = Boolean(motionQuery && motionQuery.matches);
      const lowBattery = Boolean(
        batteryObj && !batteryObj.charging && typeof batteryObj.level === "number" && batteryObj.level <= 0.2
      );

      let reason = null;
      if (lowBattery) reason = "Batería baja detectada (modo ahorro)";
      else if (saveData) reason = "Ahorro de datos activo";
      else if (reducedMotion) reason = "Movimiento reducido del sistema";

      const active = Boolean(reason);
      setEcoState({ isEcoMode: active, ecoReason: reason });

      if (typeof document !== "undefined") {
        document.documentElement.classList.toggle("eco-low-power", active);
      }
    };

    evaluateEco();

    if (motionQuery && motionQuery.addEventListener) {
      motionQuery.addEventListener("change", evaluateEco);
    }

    if (navigator.connection && navigator.connection.addEventListener) {
      navigator.connection.addEventListener("change", evaluateEco);
    }

    if (typeof navigator.getBattery === "function") {
      navigator
        .getBattery()
        .then((bat) => {
          batteryObj = bat;
          evaluateEco();
          bat.addEventListener("levelchange", evaluateEco);
          bat.addEventListener("chargingchange", evaluateEco);
        })
        .catch(() => {});
    }

    return () => {
      if (motionQuery && motionQuery.removeEventListener) {
        motionQuery.removeEventListener("change", evaluateEco);
      }
      if (navigator.connection && navigator.connection.removeEventListener) {
        navigator.connection.removeEventListener("change", evaluateEco);
      }
      if (batteryObj) {
        batteryObj.removeEventListener("levelchange", evaluateEco);
        batteryObj.removeEventListener("chargingchange", evaluateEco);
      }
    };
  }, []);

  return ecoState;
}
