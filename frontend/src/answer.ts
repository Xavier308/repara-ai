export type Block = { kind: 'text' | 'numbers' | 'dashes'; lines: string[]; start: number };

/** Lo justo de Markdown que se le pide al modelo: párrafos y listas. */
export function blocks(content: string): Block[] {
  const result: Block[] = [];
  for (const raw of content.split('\n')) {
    const line = raw.trim().replace(/^#+\s*/, '');
    if (!line) continue;
    const number = /^(\d+)[.)]\s+(.*)$/.exec(line);
    const dash = /^[-*•]\s+(.*)$/.exec(line);
    const kind = number ? 'numbers' : dash ? 'dashes' : 'text';
    const body = number?.[2] ?? dash?.[1] ?? line;
    const last = result.at(-1);
    if (last && kind !== 'text' && last.kind === kind) last.lines.push(body);
    else result.push({ kind, lines: [body], start: Number(number?.[1] ?? 1) });
  }
  return result;
}
