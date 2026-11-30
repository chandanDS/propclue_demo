import { useEffect, useRef, useState } from "react";

interface RecognitionResult { isFinal: boolean; 0: { transcript: string } }
interface RecognitionEvent { results: { length: number; [index: number]: RecognitionResult } }
interface Recognition {
  lang: string; interimResults: boolean; continuous: boolean;
  onresult: ((event: RecognitionEvent) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void; stop(): void; abort(): void;
}
type VoiceWindow = Window & { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };

export function useVoice(onText: (text: string) => void, onFinal: (text: string) => void) {
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [error, setError] = useState("");
  const recognition = useRef<Recognition | null>(null);
  const callbacks = useRef({ onText, onFinal });
  callbacks.current = { onText, onFinal };
  const browser = window as VoiceWindow;
  const Constructor = browser.SpeechRecognition ?? browser.webkitSpeechRecognition;
  const canSpeak = "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
  const stopSpeech = () => { if (canSpeak) window.speechSynthesis.cancel(); setSpeaking(false); };
  const speak = (text: string) => {
    if (!canSpeak) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text.replace(/₹/g, " rupees "));
    utterance.lang = "en-IN";
    utterance.onend = () => setSpeaking(false);
    utterance.onerror = () => { setSpeaking(false); setError("Audio playback was interrupted. You can read the answer below."); };
    setSpeaking(true);
    window.speechSynthesis.speak(utterance);
  };
  const toggle = () => {
    if (recognition.current) { recognition.current.stop(); return; }
    if (!Constructor) { setError("Voice input is unavailable in this browser. Please type your question."); return; }
    stopSpeech(); setError("");
    const rec = new Constructor();
    let submitted = false;
    rec.lang = "en-IN"; rec.interimResults = true; rec.continuous = false;
    rec.onresult = (event) => {
      let text = "", final = false;
      for (let i = 0; i < event.results.length; i++) {
        text += event.results[i][0].transcript + " ";
        final = final || event.results[i].isFinal;
      }
      text = text.trim().slice(0, 1200);
      callbacks.current.onText(text);
      if (final && text && !submitted) { submitted = true; rec.stop(); callbacks.current.onFinal(text); }
    };
    rec.onerror = (event) => {
      if (event.error !== "aborted") setError(event.error === "not-allowed"
        ? "Microphone permission was denied. Allow microphone access or type your question."
        : "Voice input could not finish. Try again or type your question.");
      setListening(false);
    };
    rec.onend = () => { recognition.current = null; setListening(false); };
    recognition.current = rec;
    try { rec.start(); setListening(true); }
    catch { recognition.current = null; setListening(false); setError("The microphone could not start. Please type your question."); }
  };
  useEffect(() => () => {
    const rec = recognition.current;
    if (rec) { rec.onresult = null; rec.onerror = null; rec.onend = null; rec.abort(); }
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  }, []);
  return { canListen: !!Constructor, canSpeak, listening, speaking, error, toggle, speak, stopSpeech };
}
