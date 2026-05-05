import { ReactNode } from "react";

type Tom =
  | "azul"
  | "verde"
  | "amarelo"
  | "vermelho"
  | "cinza";

const classes: Record<Tom, string> = {
  azul: "bg-blue-100 text-blue-800 border-blue-200",
  verde: "bg-green-100 text-green-800 border-green-200",
  amarelo: "bg-yellow-100 text-yellow-800 border-yellow-200",
  vermelho: "bg-red-100 text-red-800 border-red-200",
  cinza: "bg-slate-100 text-slate-700 border-slate-200",
};

export function Badge({ tom, children }: { tom: Tom; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium ${classes[tom]}`}>
      {children}
    </span>
  );
}

export function BadgeStatusExecucao({ status }: { status: string }) {
  if (status === "em_andamento" || status === "pendente")
    return <Badge tom="azul">Em andamento</Badge>;
  if (status === "concluido") return <Badge tom="verde">Concluído</Badge>;
  if (status === "erro_parcial") return <Badge tom="amarelo">Parcial</Badge>;
  if (status === "cancelado") return <Badge tom="cinza">Cancelado</Badge>;
  if (status === "erro") return <Badge tom="vermelho">Erro</Badge>;
  if (status === "erro_sessao") return <Badge tom="vermelho">Cookie expirou</Badge>;
  if (status === "erro_har") return <Badge tom="vermelho">HAR incompatível</Badge>;
  return <Badge tom="cinza">{status}</Badge>;
}
