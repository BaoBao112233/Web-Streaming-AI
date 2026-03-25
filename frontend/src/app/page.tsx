import dynamic from "next/dynamic";

// Dynamically import VoiceAssistant to avoid SSR issues with Web Audio API
const VoiceAssistant = dynamic(
  () => import("@/components/VoiceAssistant"),
  { ssr: false }
);

export default function Home() {
  return <VoiceAssistant />;
}
