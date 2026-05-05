export function somenteDigitos(valor: string): string {
  return (valor || "").replace(/\D/g, "");
}

export function formatarCpf(cpf: string | null | undefined): string {
  const d = somenteDigitos(cpf || "");
  if (d.length !== 11) return cpf || "";
  return `${d.slice(0, 3)}.${d.slice(3, 6)}.${d.slice(6, 9)}-${d.slice(9)}`;
}

export function aplicarMascaraCpf(valor: string): string {
  const d = somenteDigitos(valor).slice(0, 11);
  const partes: string[] = [];
  if (d.length > 0) partes.push(d.slice(0, 3));
  if (d.length > 3) partes[partes.length - 1] = `${partes[partes.length - 1]}.${d.slice(3, 6)}`;
  if (d.length > 6) partes[partes.length - 1] = `${partes[partes.length - 1]}.${d.slice(6, 9)}`;
  if (d.length > 9) partes[partes.length - 1] = `${partes[partes.length - 1]}-${d.slice(9, 11)}`;
  return partes.join("");
}

export function cpfValido(cpf: string): boolean {
  const d = somenteDigitos(cpf);
  if (d.length !== 11) return false;
  if (/^(\d)\1+$/.test(d)) return false;
  const calc = (fatia: string, pesoInicial: number): number => {
    let soma = 0;
    for (let i = 0; i < fatia.length; i++) soma += parseInt(fatia[i], 10) * (pesoInicial - i);
    const resto = (soma * 10) % 11;
    return resto === 10 ? 0 : resto;
  };
  const dig1 = calc(d.slice(0, 9), 10);
  const dig2 = calc(d.slice(0, 10), 11);
  return dig1 === parseInt(d[9], 10) && dig2 === parseInt(d[10], 10);
}
