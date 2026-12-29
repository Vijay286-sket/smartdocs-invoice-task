/** Show an amount with two decimals, or more only if it really has them. */
export function formatAmount(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "Not found";
  const [whole, decimals = ""] = value.split(".");
  const trimmed = decimals.replace(/0+$/, "").padEnd(2, "0");
  return `${whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",")}.${trimmed}`;
}

export function formatMoney(
  currency: string | null | undefined,
  value: string | null | undefined
): string {
  const amount = formatAmount(value);
  if (amount === "Not found") return amount;
  return `${currency ?? "Currency?"} ${amount}`;
}
