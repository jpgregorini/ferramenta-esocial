import { createContext, useContext, useEffect, useState, ReactNode } from "react";
import { apiGet, getPrefeituraId, setPrefeituraId } from "../api/client";
import type { Prefeitura, Usuario } from "../api/tipos";

interface PrefeituraState {
  prefeituras: Prefeitura[];
  selecionada: Prefeitura | null;
  selecionar: (id: string) => void;
  carregando: boolean;
}

const PrefeituraContext = createContext<PrefeituraState | null>(null);

export function PrefeituraProvider({
  usuario,
  children,
}: {
  usuario: Usuario | null;
  children: ReactNode;
}) {
  const [prefeituras, setPrefeituras] = useState<Prefeitura[]>([]);
  const [selecionada, setSelecionada] = useState<Prefeitura | null>(null);
  const [carregando, setCarregando] = useState(false);

  useEffect(() => {
    if (!usuario) {
      setPrefeituras([]);
      setSelecionada(null);
      return;
    }
    setCarregando(true);
    apiGet<Prefeitura[]>("/api/prefeituras")
      .then((lista) => {
        setPrefeituras(lista);
        if (usuario.prefeitura_id) {
          const propria = lista.find((p) => p.id === usuario.prefeitura_id) ?? null;
          setSelecionada(propria);
          if (propria) setPrefeituraId(propria.id);
          return;
        }
        const salvo = getPrefeituraId();
        const encontrada = lista.find((p) => p.id === salvo) ?? lista[0] ?? null;
        setSelecionada(encontrada);
        if (encontrada) setPrefeituraId(encontrada.id);
      })
      .catch(() => setPrefeituras([]))
      .finally(() => setCarregando(false));
  }, [usuario?.id]);

  function selecionar(id: string) {
    const encontrada = prefeituras.find((p) => p.id === id) ?? null;
    setSelecionada(encontrada);
    setPrefeituraId(encontrada?.id ?? null);
  }

  return (
    <PrefeituraContext.Provider value={{ prefeituras, selecionada, selecionar, carregando }}>
      {children}
    </PrefeituraContext.Provider>
  );
}

export function usePrefeitura(): PrefeituraState {
  const ctx = useContext(PrefeituraContext);
  if (!ctx) throw new Error("usePrefeitura precisa estar dentro de PrefeituraProvider");
  return ctx;
}
