import { createContext, useCallback, useContext, useState, ReactNode } from "react";

type Tom = "sucesso" | "erro" | "aviso" | "info";
interface Toast {
  id: number;
  tom: Tom;
  mensagem: string;
}

interface Ctx {
  toast: (tom: Tom, mensagem: string) => void;
}

const ToastCtx = createContext<Ctx | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);

  const toast = useCallback((tom: Tom, mensagem: string) => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, tom, mensagem }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4500);
  }, []);

  return (
    <ToastCtx.Provider value={{ toast }}>
      {children}
      <div className="fixed top-4 right-4 z-50 flex flex-col gap-2 w-80">
        {toasts.map((t) => (
          <div
            key={t.id}
            className={
              "rounded-md px-4 py-3 text-sm shadow-lg border " +
              (t.tom === "sucesso"
                ? "bg-green-50 border-green-200 text-green-800"
                : t.tom === "erro"
                  ? "bg-red-50 border-red-200 text-red-800"
                  : t.tom === "aviso"
                    ? "bg-yellow-50 border-yellow-200 text-yellow-800"
                    : "bg-blue-50 border-blue-200 text-blue-800")
            }
          >
            {t.mensagem}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export function useToast(): Ctx {
  const ctx = useContext(ToastCtx);
  if (!ctx) throw new Error("useToast precisa estar dentro de ToastProvider");
  return ctx;
}
