"use client";
import React, { useState } from "react";
import { submitUserFeedback } from "@/infrastructure/api";

export default function FeedbackModal({ isOpen, onClose, defaultRole = "estudiante" }) {
  const [rol, setRol] = useState(defaultRole);
  const [rating, setRating] = useState(5);
  const [comentario, setComentario] = useState("");
  const [isSending, setIsSending] = useState(false);
  const [sentMessage, setSentMessage] = useState("");
  const [error, setError] = useState("");

  if (!isOpen) return null;

  const handleSubmit = async (e) => {
    e.preventDefault();
    setIsSending(true);
    setError("");
    try {
      const res = await submitUserFeedback({
        rol,
        calificacion_rendimiento: rating,
        comentario: comentario.trim() || null,
      });
      setSentMessage(res.message || "Gracias por compartir tu experiencia.");
      setComentario("");
      setTimeout(() => {
        setSentMessage("");
        onClose();
      }, 1600);
    } catch (err) {
      setError(err.message || "No se pudo enviar el comentario en este momento.");
    } finally {
      setIsSending(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[110] flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm">
      <div className="bg-white rounded-3xl shadow-2xl border border-slate-100 max-w-md w-full p-6 sm:p-8 relative">
        <button
          type="button"
          onClick={onClose}
          aria-label="Cerrar ventana de comentarios"
          className="absolute top-4 right-4 w-9 h-9 rounded-full bg-slate-100 hover:bg-slate-200 text-slate-600 flex items-center justify-center transition-colors"
        >
          <span className="material-symbols-outlined text-lg">close</span>
        </button>

        <div className="mb-5">
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-50 text-emerald-700 text-xs font-bold mb-2">
            <span className="material-symbols-outlined text-sm">eco</span>
            Mejora Continua y Rendimiento
          </span>
          <h3 className="text-xl font-black text-slate-800">Tu opinión nos ayuda a mejorar</h3>
          <p className="text-xs text-slate-500 mt-1">
            Este formulario es 100% anónimo (sin nombres ni DNI) y nos permite optimizar la rapidez y eficiencia de la plataforma.
          </p>
        </div>

        {sentMessage ? (
          <div className="p-4 rounded-2xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-sm font-semibold flex items-center gap-2">
            <span className="material-symbols-outlined text-emerald-600">check_circle</span>
            <span>{sentMessage}</span>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-bold text-slate-700 mb-1.5">Participo como</label>
              <div className="grid grid-cols-3 gap-2">
                {[
                  { id: "estudiante", label: "Estudiante" },
                  { id: "tutor", label: "Docente / Tutor" },
                  { id: "apoderado", label: "Apoderado" },
                ].map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setRol(item.id)}
                    className={`py-2 px-2 rounded-xl text-xs font-bold border transition-all ${
                      rol === item.id
                        ? "bg-primary text-white border-primary"
                        : "bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100"
                    }`}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label className="block text-xs font-bold text-slate-700 mb-1.5">
                ¿Qué tan rápida y clara te pareció la plataforma? ({rating}/5)
              </label>
              <div className="flex justify-between gap-2">
                {[1, 2, 3, 4, 5].map((val) => (
                  <button
                    key={val}
                    type="button"
                    onClick={() => setRating(val)}
                    className={`flex-1 py-2.5 rounded-xl font-black text-sm border transition-all ${
                      rating === val
                        ? "bg-primary text-white border-primary shadow-md"
                        : "bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100"
                    }`}
                  >
                    {val}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label className="block text-xs font-bold text-slate-700 mb-1.5" htmlFor="feedback-comment">
                Sugerencia de rendimiento o usabilidad (opcional)
              </label>
              <textarea
                id="feedback-comment"
                rows={3}
                maxLength={500}
                value={comentario}
                onChange={(e) => setComentario(e.target.value)}
                placeholder="Ej: La carga fue rápida en el laboratorio escolar, me gustó el auto-avance..."
                className="w-full bg-slate-50 focus:bg-white text-sm text-slate-800 p-3 rounded-xl border border-slate-200 focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none resize-none"
              />
            </div>

            {error && (
              <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs font-semibold">
                {error}
              </div>
            )}

            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={onClose}
                className="px-4 py-2.5 rounded-xl text-xs font-bold text-slate-600 hover:bg-slate-100 transition-colors"
              >
                Cancelar
              </button>
              <button
                type="submit"
                disabled={isSending}
                className="px-5 py-2.5 rounded-xl text-xs font-bold bg-primary text-white hover:bg-primary-container disabled:opacity-50 transition-colors flex items-center gap-1.5"
              >
                <span className="material-symbols-outlined text-sm">send</span>
                {isSending ? "Enviando..." : "Enviar comentario"}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
