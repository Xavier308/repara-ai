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

const plain = (text: string) =>
  text
    .replace(/\[\[\d+\]\]/g, '')
    .replaceAll('**', '')
    .replace(/→/g, ', ')
    .replace(/\s+/g, ' ')
    .replace(/\s+([.,;:])/g, '$1')
    .trim();

const MIN_STEPS = 3;

/** Lo que se lee de un tirón. Con varios pasos numerados, cada uno va aparte y se espera. */
export function spokenParts(content: string): { text: string; step: boolean }[] {
  const all = blocks(content);
  const steps = all.reduce((n, b) => n + (b.kind === 'numbers' ? b.lines.length : 0), 0);
  const parts: { text: string; step: boolean }[] = [];
  for (const block of all) {
    block.lines.forEach((line, index) => {
      const step = block.kind === 'numbers' && steps >= MIN_STEPS;
      const said = /[.!?:;]$/.test(plain(line)) ? plain(line) : `${plain(line)}.`;
      const text = block.kind === 'numbers' ? `${block.start + index}. ${said}` : said;
      const last = parts.at(-1);
      // Una advertencia entre dos pasos se lee con el anterior.
      if (step || !last) parts.push({ text, step });
      else last.text += ` ${text}`;
    });
  }
  return parts;
}
