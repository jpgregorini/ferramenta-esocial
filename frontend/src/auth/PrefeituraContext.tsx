import { createContext, useCallback, useContext, useEffect, useState, ReactNode } from "react";
import { apiGet, getPrefeituraId, setPrefeituraId } from "../api/client";
import type { Prefeitura, Usuario } from "../api/tipos";

interface PrefeituraState {
  prefeituras: Prefeitura[];
  selecionada: Prefeitura | null;
  selecionar: (id: string) => void;
  carregando: boolean;
  pronto: boolean;
  recarregar: () => Promise<void>;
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
  const [pronto, setPronto] = useState(false);

  const carregar = useCallback(async () => {
    if (!usuario) {
      setPrefeituras([]);
      setSelecionada(null);
      setPronto(true);
      return;
    }
    setCarregando(true);
    try {
      const lista = await apiGet<Prefeitura[]>("/api/prefeituras");
      setPrefeituras(lista);

      if (usuario.prefeitura_id) {
        const propria = lista.find((p) => p.id === usuario.prefeitura_id) ?? null;
        setSelecionada(propria);
        setPrefeituraId(propria?.id ?? null);
        return;
      }

      if (lista.length === 0) {
        // Tenant sem prefeituras: limpa qualquer id residual no localStorage
        // para evitar enviar prefeitura_id de outro tenant em requests.
        setSelecionada(null);
        setPrefeituraId(null);
        return;
      }

      const salvo = getPrefeituraId();
      const encontrada = lista.find((p) => p.id === salvo) ?? lista[0];
      setSelecionada(encontrada);
      setPrefeituraId(encontrada.id);
    } catch {
      setPrefeituras([]);
      setSelecionada(null);
      setPrefeituraId(null);
    } finally {
      setCarregando(false);
      setPronto(true);
    }
  }, [usuario?.id, usuario?.prefeitura_id]);

  useEffect(() => {
    carregar();
  }, [carregar]);

  function selecionar(id: string) {
    const encontrada = prefeituras.find((p) => p.id === id) ?? null;
    setSelecionada(encontrada);
    setPrefeituraId(encontrada?.id ?? null);
  }

  return (
    <PrefeituraContext.Provider
      value={{ prefeituras, selecionada, selecionar, carregando, pronto, recarregar: carregar }}
    >
      {children}
    </PrefeituraContext.Provider>
  );
}

export function usePrefeitura(): PrefeituraState {
  const ctx = useContext(PrefeituraContext);
  if (!ctx) throw new Error("usePrefeitura precisa estar dentro de PrefeituraProvider");
  return ctx;
}
