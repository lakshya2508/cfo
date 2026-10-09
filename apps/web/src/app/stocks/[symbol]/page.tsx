import { Terminal } from "@/components/terminal";

export default async function StockPage({ params }: PageProps<"/stocks/[symbol]">) {
  const { symbol } = await params;
  return <Terminal initialSymbol={symbol.toUpperCase()} />;
}
