/** refundAmount preserves capture precision. Round once after summing refund lines. */
export function refundAmount(lines: number[]): number {
  return Math.round(lines.reduce((total, line) => total + line, 0) * 100) / 100;
}

export function refundReceiptId(capture: string, sequence: number): string {
  return `${capture}/${sequence}`;
}
