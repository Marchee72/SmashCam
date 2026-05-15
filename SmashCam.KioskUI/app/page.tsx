"use client";
import { useState } from "react";

export default function Home() {
  const [matchId, setMatchId] = useState<string | null>(null);
  const [status, setStatus] = useState<string>("IDLE"); // IDLE, RECORDING, PROCESSING
  const [highlightUrl, setHighlightUrl] = useState<string | null>(null);

  const startMatch = async () => {
    try {
      const res = await fetch("http://localhost:5000/api/match/start", { method: "POST" });
      const data = await res.json();
      setMatchId(data.matchId);
      setStatus("RECORDING");
    } catch (e) {
      console.error(e);
      alert("Error al iniciar partido. ¿Está el backend encendido?");
    }
  };

  const endMatch = async () => {
    if (!matchId) return;
    try {
      await fetch(`http://localhost:5000/api/match/end/${matchId}`, { method: "POST" });
      setStatus("PROCESSING");
      pollStatus(matchId);
    } catch (e) {
      console.error(e);
      alert("Error al finalizar partido.");
    }
  };

  const pollStatus = (id: string) => {
    const interval = setInterval(async () => {
      try {
        const res = await fetch(`http://localhost:5000/api/match/status/${id}`);
        const data = await res.json();

        if (data.status === "COMPLETED") {
          setStatus("COMPLETED");
          setHighlightUrl(data.highlightUrl);
          clearInterval(interval);
        }
      } catch (e) {
        console.error(e);
      }
    }, 3000);
  };

  return (
    <div className="min-h-screen bg-slate-900 text-white flex flex-col items-center justify-center font-sans">
      <h1 className="text-5xl font-bold mb-2">SmashCam</h1>
      <p className="text-slate-400 mb-10 text-xl">Kiosco de Jugadores</p>

      <div className="bg-slate-800 p-10 rounded-2xl shadow-xl w-full max-w-md text-center">
        {status === "IDLE" && (
          <div>
            <h2 className="text-2xl mb-6">¿Listos para jugar?</h2>
            <button
              onClick={startMatch}
              className="w-full bg-emerald-500 hover:bg-emerald-600 text-white font-bold py-4 rounded-xl text-xl transition-all"
            >
              ▶ INICIAR PARTIDO
            </button>
          </div>
        )}

        {status === "RECORDING" && (
          <div>
            <div className="flex items-center justify-center mb-6">
              <div className="w-4 h-4 bg-red-500 rounded-full animate-pulse mr-3"></div>
              <h2 className="text-2xl text-red-400 font-bold">Grabando Partido</h2>
            </div>
            <p className="text-slate-400 mb-8">¡A darlo todo en la cancha!</p>
            <button
              onClick={endMatch}
              className="w-full bg-red-600 hover:bg-red-700 text-white font-bold py-4 rounded-xl text-xl transition-all"
            >
              ⏹ FINALIZAR PARTIDO
            </button>
          </div>
        )}

        {status === "PROCESSING" && (
          <div>
            <div className="mb-6 flex justify-center">
              <div className="animate-spin rounded-full h-12 w-12 border-t-2 border-b-2 border-emerald-500"></div>
            </div>
            <h2 className="text-2xl mb-2 text-emerald-400">Procesando Video</h2>
            <p className="text-slate-400">La IA de SmashCam está analizando las mejores jugadas...</p>
          </div>
        )}

        {status === "COMPLETED" && (
          <div>
            <div className="text-6xl mb-4">🎉</div>
            <h2 className="text-2xl mb-4 text-emerald-400 font-bold">¡Highlights Listos!</h2>
            <p className="text-slate-300 mb-6">Te hemos enviado el resumen por WhatsApp.</p>
            {highlightUrl && (
              <a
                href={highlightUrl}
                target="_blank"
                rel="noreferrer"
                className="inline-block bg-blue-500 hover:bg-blue-600 text-white font-bold py-3 px-6 rounded-xl transition-all w-full"
              >
                Ver Video Ahora
              </a>
            )}
            <button
              onClick={() => {
                setStatus("IDLE");
                setMatchId(null);
                setHighlightUrl(null);
              }}
              className="mt-4 w-full bg-slate-700 hover:bg-slate-600 text-white font-bold py-3 rounded-xl transition-all"
            >
              Volver al Inicio
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
