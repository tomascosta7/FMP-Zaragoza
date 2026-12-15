import { useState } from "react";
import { api, ZARAGOZA_ID } from "../api";

export function Crest({ teamId, name, size = 44 }: { teamId: number; name: string; size?: number }) {
  const [failed, setFailed] = useState(false);
  const initials = name
    .replace("CASADEMONT ", "")
    .split(/\s+/)
    .map((w) => w[0])
    .join("")
    .slice(0, 3);
  if (failed) {
    return (
      <div className="crest-fallback" style={{
        width: size, height: size, fontSize: size * 0.34,
        background: teamId === ZARAGOZA_ID ? "var(--red)" : "var(--navy)",
      }}>
        {initials}
      </div>
    );
  }
  return <img src={api.crestUrl(teamId)} alt={name} width={size} height={size} style={{ objectFit: "contain" }}
    onError={() => setFailed(true)} />;
}
