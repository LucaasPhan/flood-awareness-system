"use client";
import { useState, useRef, useEffect, useCallback } from "react";
import axios from "axios";

interface WaterLevelEntry {
  label: string;
  time: string;
  level_m: number;
  rise_m: number;
  alert: { level: string; action: string; color: string };
}

interface PredictionResult {
  predict: boolean;
  station: string;
  distance_km: number;
  risk_tier: string;
  risk_icon: string;
  probability: number;
  current_water_level: WaterLevelEntry | null;
}

const TIER_COLORS: Record<string, string> = {
  Safe: "bg-green-100 text-green-800 border-green-300",
  Watch: "bg-yellow-100 text-yellow-800 border-yellow-300",
  Warning: "bg-orange-100 text-orange-800 border-orange-300",
  Danger: "bg-red-100 text-red-800 border-red-300",
};

// ── Debug: preset test locations ──────────────────────────────────────────────
const DEBUG_PRESETS = [
  { label: "Phu Yen Ba River", lat: "13.0955", lon: "109.0825", note: "Ba River station" },
  { label: "Phu Yen Ky Lo", lat: "13.34", lon: "109.03", note: "Ky Lo River station" },
  { label: "Da Nang Coast", lat: "16.0544", lon: "108.2022", note: "Urban coastal area" },
  { label: "Quang Ngai", lat: "15.1208", lon: "108.8025", note: "Tra Khuc basin" },
  { label: "Nha Trang", lat: "12.2388", lon: "109.1967", note: "Khanh Hoa coast" },
  { label: "High Flood (Historical)", lat: "13.34", lon: "109.03", date: "2025-11-08", note: "Simulate peak flood" },
];

export default function Home() {
  const [lat, setLat] = useState("");
  const [lon, setLon] = useState("");
  const [result, setResult] = useState<PredictionResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const requestActive = useRef(false);
  const hasSucceeded = useRef(false);

  // Debug state
  const [debugOpen, setDebugOpen] = useState(false);
  const [debugRequest, setDebugRequest] = useState<object | null>(null);
  const [debugResponse, setDebugResponse] = useState<object | null>(null);
  const [debugError, setDebugError] = useState<string | null>(null);
  const [debugMs, setDebugMs] = useState<number | null>(null);
  const [debugDate, setDebugDate] = useState("");

  // Ctrl+Shift+D toggles debug panel
  const handleKeyDown = useCallback((e: KeyboardEvent) => {
    if (e.ctrlKey && e.shiftKey && e.key === "D") {
      e.preventDefault();
      setDebugOpen((v) => !v);
    }
  }, []);

  useEffect(() => {
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [handleKeyDown]);

  const getLocation = () => {
    setError("");
    hasSucceeded.current = false;
    requestActive.current = true;

    navigator.geolocation.getCurrentPosition(
      (pos) => {
        hasSucceeded.current = true;
        requestActive.current = false;
        setLat(pos.coords.latitude.toString());
        setLon(pos.coords.longitude.toString());
        setError("");
      },
      (err) => {
        setTimeout(() => {
          if (!hasSucceeded.current) setError(err.message);
          requestActive.current = false;
        }, 1000);
      },
      { enableHighAccuracy: true, timeout: 5000, maximumAge: 0 }
    );
  };

  const predict = async () => {
    setLoading(true);
    setError("");
    setResult(null);

    const payload: any = {
      lat: parseFloat(lat),
      lon: parseFloat(lon)
    };

    if (debugDate) {
      payload.date = debugDate;
    }

    setDebugRequest(payload);
    setDebugResponse(null);
    setDebugError(null);
    setDebugMs(null);

    const t0 = performance.now();
    try {
      const res = await axios.post(
        `${process.env.NEXT_PUBLIC_API_URL}/flood-predictions`,
        payload
      );
      setDebugMs(Math.round(performance.now() - t0));
      setDebugResponse(res.data);
      if (res.data && !res.data.predict) {
        setError("No data available for this location.");
      } else {
        setResult(res.data);
        setError("");
      }
    } catch (err) {
      setDebugMs(Math.round(performance.now() - t0));
      const msg = axios.isAxiosError(err)
        ? `${err.response?.status ?? "Network Error"}: ${JSON.stringify(err.response?.data ?? err.message)}`
        : String(err);
      setDebugError(msg);
      setError("Prediction failed. Is the backend running?");
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="min-h-screen bg-gray-50 p-6 max-w-lg mx-auto">
      {/* Header */}
      <div className="flex items-start justify-between mb-1">
        <h1 className="text-2xl font-bold text-blue-900">🌊 Flood Awareness</h1>
        {/* Small hidden debug toggle — visible on hover */}
        <button
          onClick={() => setDebugOpen((v) => !v)}
          title="Toggle Debug Panel (Ctrl+Shift+D)"
          className="text-[10px] text-gray-300 hover:text-gray-500 transition-colors px-1 mt-1 select-none"
        >
          {debugOpen ? "■ debug" : "○ debug"}
        </button>
      </div>
      <p className="text-gray-500 text-sm mb-4">Central Vietnam — Real-time flood risk</p>

      {/* ── Debug Panel ─────────────────────────────────────────── */}
      {debugOpen && (
        <div className="mb-4 rounded-xl border border-dashed border-amber-400 bg-amber-50 p-4 space-y-3 text-xs">
          <p className="font-semibold text-amber-700 flex items-center gap-1">
            🛠 Debug Mode
            <span className="ml-auto font-normal text-amber-500">Ctrl+Shift+D to close</span>
          </p>

          <div className="border-t border-amber-200 pt-3 mt-3">
            <p className="text-amber-600 font-medium mb-1">📅 Temporal Debug (Date Override)</p>
            <div className="flex gap-2">
              <input
                type="date"
                className="flex-1 bg-white border border-amber-200 rounded-lg px-2 py-1"
                value={debugDate}
                onChange={(e) => setDebugDate(e.target.value)}
              />
              <button
                onClick={() => setDebugDate("")}
                className="px-2 py-1 bg-amber-200 text-amber-700 rounded-lg hover:bg-amber-300"
              >
                Reset to Live
              </button>
            </div>
            <p className="text-[10px] text-amber-500 mt-1 italic">
              *Backend must support a "date" parameter to return historical data.
            </p>
          </div>

          {/* Presets */}
          <div>
            <p className="text-amber-600 font-medium mb-1">Test Locations</p>
            <div className="grid grid-cols-2 gap-1">
              {DEBUG_PRESETS.map((p) => (
                <button
                  key={p.label}
                  onClick={() => { setLat(p.lat); setLon(p.lon); setError(""); if (p.date) setDebugDate(p.date); }}
                  className="text-left bg-white border border-amber-200 rounded-lg px-2 py-1.5 hover:bg-amber-100 transition-colors"
                >
                  <span className="font-medium text-gray-700">{p.label}</span>
                  <br />
                  <span className="text-gray-400">{p.note}</span>
                </button>
              ))}
            </div>
          </div>

          {/* Current coords */}
          <div className="font-mono bg-white border border-amber-200 rounded-lg p-2 text-gray-600">
            lat: <span className="text-blue-600">{lat || "—"}</span>
            {"  "}lon: <span className="text-blue-600">{lon || "—"}</span>
          </div>

          {/* Request */}
          {debugRequest && (
            <div>
              <p className="text-amber-600 font-medium mb-1">
                → Request
                {debugMs !== null && (
                  <span className="ml-2 text-gray-400">({debugMs} ms)</span>
                )}
              </p>
              <pre className="bg-gray-900 text-green-300 rounded-lg p-2 overflow-x-auto text-[11px]">
                {JSON.stringify(debugRequest, null, 2)}
              </pre>
            </div>
          )}

          {/* Response */}
          {debugResponse && (
            <div>
              <p className="text-amber-600 font-medium mb-1">← Response</p>
              <pre className="bg-gray-900 text-green-300 rounded-lg p-2 overflow-x-auto text-[11px] max-h-64">
                {JSON.stringify(debugResponse, null, 2)}
              </pre>
            </div>
          )}

          {/* Error */}
          {debugError && (
            <div>
              <p className="text-red-500 font-medium mb-1">✗ Error</p>
              <pre className="bg-gray-900 text-red-400 rounded-lg p-2 overflow-x-auto text-[11px]">
                {debugError}
              </pre>
            </div>
          )}
        </div>
      )}

      {/* ── Location Input ───────────────────────────────────────── */}
      <div className="bg-white rounded-xl shadow p-4 mb-4 space-y-3">
        <button
          onClick={getLocation}
          className="w-full bg-blue-600 text-white py-2 rounded-lg text-sm font-medium"
        >
          📍 Use My Location
        </button>
        <div className="flex gap-2">
          <input
            className="flex-1 border rounded-lg px-3 py-2 text-sm"
            placeholder="Latitude"
            value={lat}
            onChange={(e) => setLat(e.target.value)}
          />
          <input
            className="flex-1 border rounded-lg px-3 py-2 text-sm"
            placeholder="Longitude"
            value={lon}
            onChange={(e) => setLon(e.target.value)}
          />
        </div>
        <button
          onClick={predict}
          disabled={loading || !lat || !lon}
          className="w-full bg-gray-900 text-white py-2 rounded-lg text-sm font-medium disabled:opacity-50"
        >
          {loading ? "Checking..." : "Check Flood Risk"}
        </button>
        {error && <p className="text-red-500 text-xs">{error}</p>}
      </div>

      {/* ── Result ──────────────────────────────────────────────── */}
      {result && result.predict && (
        <div className="space-y-3">
          {/* Risk Badge */}
          <div className={`rounded-xl border-2 p-4 ${TIER_COLORS[result.risk_tier]}`}>
            <div className="flex items-center justify-between">
              <div>
                <p className="text-3xl font-bold">{result.risk_icon} {result.risk_tier.toUpperCase()}</p>
                <p className="text-sm mt-1">Flood probability: {(result.probability * 100).toFixed(0)}%</p>
                <p className="text-xs opacity-70 mt-1">
                  Via {result.station} ({result.distance_km}km away)
                </p>
              </div>
              {/* Probability ring */}
              <div className="w-16 h-16 relative">
                <svg viewBox="0 0 36 36" className="rotate-[-90deg]">
                  <circle cx="18" cy="18" r="15.9" fill="none" stroke="#e5e7eb" strokeWidth="3" />
                  <circle
                    cx="18" cy="18" r="15.9" fill="none"
                    stroke="currentColor" strokeWidth="3"
                    strokeDasharray={`${result.probability * 100} 100`}
                  />
                </svg>
                <span className="absolute inset-0 flex items-center justify-center text-xs font-bold">
                  {(result.probability * 100).toFixed(0)}%
                </span>
              </div>
            </div>
          </div>

          {/* Current Water Level */}
          {result.current_water_level && (
            <div className="bg-white rounded-xl shadow p-4">
              <h2 className="font-semibold text-gray-700 mb-3 text-sm">💧 Current Water Level</h2>
              <div className="flex items-center justify-between text-sm">
                <div>
                  <span className="font-medium">{result.current_water_level.label}</span>
                  <span className="text-gray-400 text-xs ml-2">
                    {new Date(result.current_water_level.time).toLocaleDateString("en-GB", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}
                  </span>
                </div>
                <div className="text-right">
                  <p className="font-mono text-xs">{result.current_water_level.level_m.toFixed(2)}m ASL</p>
                  <p className="text-xs text-gray-500">
                    {result.current_water_level.rise_m >= 0 ? `+${result.current_water_level.rise_m.toFixed(1)}m` : `${result.current_water_level.rise_m.toFixed(1)}m`} above normal
                  </p>
                </div>
                <span className="text-lg ml-2">{result.current_water_level.alert.level.split(" ")[0]}</span>
              </div>
            </div>
          )}

          {/* Action */}
          {result.current_water_level && (
            <div className="bg-white rounded-xl shadow p-4">
              <h2 className="font-semibold text-gray-700 mb-1 text-sm">⚠️ Recommended Action</h2>
              <p className="text-sm text-gray-600">{result.current_water_level.alert.action}</p>
            </div>
          )}
        </div>
      )}
    </main>
  );
}