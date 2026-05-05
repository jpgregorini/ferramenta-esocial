import { Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { ProtectedRoute } from "./auth/ProtectedRoute";
import { Login } from "./pages/Login";
import { Dashboard } from "./pages/Dashboard";
import { Servidores } from "./pages/Servidores";
import { NovaExecucao } from "./pages/NovaExecucao";
import { Progresso } from "./pages/Progresso";
import { Relatorio } from "./pages/Relatorio";
import { Configuracoes } from "./pages/Configuracoes";
import { Admin } from "./pages/Admin";

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route
        element={
          <ProtectedRoute>
            <Layout />
          </ProtectedRoute>
        }
      >
        <Route path="/" element={<Navigate to="/dashboard" replace />} />
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/servidores" element={<Servidores />} />
        <Route path="/execucoes/nova" element={<NovaExecucao />} />
        <Route path="/execucoes/:id/progresso" element={<Progresso />} />
        <Route path="/relatorios/:id" element={<Relatorio />} />
        <Route path="/configuracoes" element={<Configuracoes />} />
        <Route path="/admin" element={<Admin />} />
      </Route>
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  );
}
