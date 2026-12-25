"use client";

import React, { useRef, useState } from "react";
import { Loader2, Mic, Square, Volume2 } from "lucide-react";
import { motion } from "motion/react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import type { AIChatResponse, LanguageCode } from "@/lib/types";
import { cn } from "@/lib/utils";

type VoiceState = "idle" | "recording" | "processing";

export function speakOwnerText(text: string, lang: LanguageCode) {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) {
    toast.info("Voice playback is not supported in this browser");
    return;
  }
  window.speechSynthesis.cancel();
  const clean = text.replace(/[*_`#]/g, "");
  const utter = new SpeechSynthesisUtterance(clean);
  utter.lang = lang === "mr" ? "mr-IN" : lang === "hi" ? "hi-IN" : "en-IN";
  utter.rate = 0.96;
  window.speechSynthesis.speak(utter);
}

export function VoiceMicButton({
  language,
  onTranscript,
  onVoiceResult,
  compact = false,
}: {
  language: LanguageCode;
  onTranscript: (text: string, detectedLang?: LanguageCode) => void;
  onVoiceResult?: (
    transcript: string,
    aiResp: AIChatResponse,
    provider: string,
    detectedLang: LanguageCode
  ) => void;
  compact?: boolean;
}) {
  const [state, setState] = useState<VoiceState>("idle");
  const [statusLabel, setStatusLabel] = useState<string>("");
  const mediaRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  function startBrowserSpeechFallback() {
    const w = window as unknown as {
      SpeechRecognition?: new () => {
        lang: string;
        interimResults: boolean;
        maxAlternatives: number;
        onresult: (e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
        onerror: () => void;
        onend: () => void;
        start: () => void;
      };
      webkitSpeechRecognition?: new () => {
        lang: string;
        interimResults: boolean;
        maxAlternatives: number;
        onresult: (e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
        onerror: () => void;
        onend: () => void;
        start: () => void;
      };
    };
    const SR = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!SR) {
      toast.info(
        "Voice keys not configured & browser SpeechRecognition unavailable — please type or tap a quick chip."
      );
      setState("idle");
      setStatusLabel("");
      return;
    }
    const rec = new SR();
    rec.lang = language === "mr" ? "mr-IN" : language === "hi" ? "hi-IN" : "en-IN";
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    setState("recording");
    setStatusLabel("Listening (Browser Speech)...");
    rec.onresult = (e) => {
      const txt = e.results?.[0]?.[0]?.transcript || "";
      if (txt) onTranscript(txt, language);
    };
    rec.onerror = () => {
      toast.error("Could not hear microphone clearly. Try typing or a quick chip.");
      setState("idle");
      setStatusLabel("");
    };
    rec.onend = () => {
      setState("idle");
      setStatusLabel("");
    };
    rec.start();
  }

  async function startRecording() {
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      startBrowserSpeechFallback();
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const preferredTypes = [
        "audio/webm;codecs=opus",
        "audio/webm",
        "audio/mp4",
        "audio/ogg",
      ];
      const chosenMime =
        typeof MediaRecorder.isTypeSupported === "function"
          ? preferredTypes.find((m) => MediaRecorder.isTypeSupported(m))
          : undefined;
      const recorder = chosenMime
        ? new MediaRecorder(stream, { mimeType: chosenMime })
        : new MediaRecorder(stream);
      chunksRef.current = [];
      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunksRef.current.push(ev.data);
      };
      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const actualMime = recorder.mimeType || chosenMime || "audio/webm";
        const ext = actualMime.includes("mp4")
          ? "mp4"
          : actualMime.includes("ogg")
          ? "ogg"
          : "webm";
        const blob = new Blob(chunksRef.current, { type: actualMime });
        setState("processing");
        setStatusLabel("Understanding Marathi / Hindi / EN...");
        try {
          const res = await api.askOwnerVoice(
            blob,
            language,
            `owner_voice.${ext}`
          );
          if (res.fallback_to_browser_stt || !res.transcript) {
            toast.info("Using browser speech recognition (no server STT key set)");
            startBrowserSpeechFallback();
            return;
          }
          if (res.ai_response && onVoiceResult) {
            onVoiceResult(
              res.transcript,
              res.ai_response,
              res.stt_provider,
              res.detected_language
            );
          } else {
            onTranscript(res.transcript, res.detected_language);
          }
        } catch {
          startBrowserSpeechFallback();
        } finally {
          setState("idle");
          setStatusLabel("");
        }
      };
      mediaRef.current = recorder;
      recorder.start();
      setState("recording");
      setStatusLabel("Listening... tap to send");
    } catch {
      startBrowserSpeechFallback();
    }
  }

  function stopRecording() {
    if (mediaRef.current && mediaRef.current.state === "recording") {
      mediaRef.current.stop();
    } else {
      setState("idle");
      setStatusLabel("");
    }
  }

  return (
    <div className={cn("flex items-center gap-2.5", compact ? "" : "w-full")}>
      <button
        type="button"
        onClick={state === "recording" ? stopRecording : startRecording}
        disabled={state === "processing"}
        className={cn(
          "relative flex items-center justify-center rounded-full transition-all cursor-pointer shadow-sm",
          compact ? "h-9 w-9" : "h-11 w-11",
          state === "recording"
            ? "bg-rose-600 text-white ring-4 ring-rose-100"
            : "bg-[#0F766E] text-white hover:bg-teal-800"
        )}
        title="Speak in Marathi, Hindi, or English"
      >
        {state === "processing" ? (
          <Loader2 className="h-4 w-4 animate-spin" />
        ) : state === "recording" ? (
          <Square className="h-3.5 w-3.5 fill-current" />
        ) : (
          <Mic className="h-4 w-4" />
        )}
      </button>

      {state === "recording" && (
        <div className="flex items-center gap-1 px-2 py-1 rounded-full bg-rose-50 border border-rose-200">
          {[0, 1, 2, 3].map((i) => (
            <motion.span
              key={i}
              className="w-1 rounded-full bg-rose-500"
              animate={{ height: [6, 16, 8, 14, 6] }}
              transition={{
                duration: 0.9,
                repeat: Infinity,
                delay: i * 0.14,
              }}
            />
          ))}
          <span className="text-[11px] font-medium text-rose-700 ml-1">
            {statusLabel}
          </span>
        </div>
      )}

      {state === "processing" && (
        <span className="text-[11px] font-medium text-[#0F766E]">
          {statusLabel}
        </span>
      )}

      {state === "idle" && !compact && (
        <span className="text-xs text-slate-500">
          Tap mic to speak ({language === "mr" ? "मराठी" : language === "hi" ? "हिंदी" : "EN"})
        </span>
      )}
    </div>
  );
}

export function SpeakAnswerIcon({
  text,
  language,
}: {
  text: string;
  language: LanguageCode;
}) {
  return (
    <button
      type="button"
      onClick={() => speakOwnerText(text, language)}
      className="inline-flex items-center gap-1 rounded-lg border border-[#E7E5E4] bg-stone-50 px-2 py-1 text-[11px] font-medium text-slate-600 hover:text-[#0F766E] hover:bg-teal-50 cursor-pointer transition-colors"
      title="Listen aloud"
    >
      <Volume2 className="h-3 w-3" />
      Listen
    </button>
  );
}
