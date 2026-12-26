// SambaNova Cloud, for the OFFLINE tools only. It is deliberately not under api/: SambaNova does not write answers,
// and keeping its client out of the request path makes that true by construction rather than by discipline.
// OpenAI-compatible: POST /v1/chat/completions. The key is passed in by the caller and never logged.

export const SAMBANOVA_BASE = "https://api.sambanova.ai/v1";
export const SAMBANOVA_MODELS = ["DeepSeek-V3.1", "Meta-Llama-3.3-70B-Instruct"];

export class SambanovaSpent extends Error {}

// Returns { text, model } or null. Throws SambanovaSpent only when every model has used up the day's free requests.
export async function askSambanova(prompt, { fetchImpl = globalThis.fetch, key, ms = 20_000, logger = console, models = SAMBANOVA_MODELS, maxTokens = 900 } = {}) {
  const token = String(key || "").trim();
  const ask = String(prompt || "").trim();
  if (!token || !ask) return null;
  let spent = 0;
  for (const model of models) {
    const stop = new AbortController();
    const timer = setTimeout(() => stop.abort(), Math.max(2000, ms));
    try {
      const response = await fetchImpl(`${SAMBANOVA_BASE}/chat/completions`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: JSON.stringify({ model, messages: [{ role: "user", content: ask }], temperature: 0.1, max_tokens: maxTokens, stream: false }),
        signal: stop.signal
      });
      if (response.status === 429) { spent += 1; logger.error?.(`  SambaNova ${model}: the day's free requests are used up`); continue; }
      if (!response.ok) { logger.error?.(`  SambaNova ${model}: HTTP ${response.status}`); continue; }
      const body = await response.json();
      const text = body?.choices?.[0]?.message?.content;
      if (typeof text === "string" && text.trim()) return { text: text.trim(), model };
      logger.error?.(`  SambaNova ${model}: the reply carried no text`);
    } catch (error) {
      // Only the kind of failure is said: a key must never reach a log line.
      logger.error?.(`  SambaNova ${model} did not answer: ${error?.name === "AbortError" ? "timed out" : error?.message || "failed"}`);
    } finally {
      clearTimeout(timer);
    }
  }
  if (spent === models.length) throw new SambanovaSpent("every SambaNova model has used up the day's free requests");
  return null;
}
