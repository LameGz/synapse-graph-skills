export function closeBatch(occurredAt: Date): string {
  const time = new Date(occurredAt);
  if (time.getUTCHours() >= 23) time.setUTCDate(time.getUTCDate() + 1);
  return time.toISOString().slice(0, 10);
}
