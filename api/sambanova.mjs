// SambaNova Cloud writes the answer when the AyurParam Space does not. OpenAI-compatible: POST /v1/chat/completions.
// The key is read from the environment and never logged; the caller passes it in, so nothing here reaches for it.
// The free tier allows 20 requests a day per model, so 429 is an ordinary answer here, not a fault: the next model is
// tried, and when both are spent the caller falls through to the plain answer built from the retrieved sources.

export const SAMBANOVA_BASE = "https://api.sambanova.ai/v1";
// DeepSeek-V3.1 first, as asked; the Llama model is the fallback when the first is spent or will not answer.
export const SAMBANOVA_MODELS = ["DeepSeek-V3.1", "Meta-Llama-3.3-70B-Instruct"];

export class SambanovaSpent extends Error {}

// Returns { text, model } or null. Never throws: a writer that cannot answer must not fail the request.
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
      if (response.status === 429) {
        spent += 1;
        logger.warn?.(`SambaNova ${model}: the day's free requests are used up`);
        continue;
      }
      if (!response.ok) {
        logger.warn?.(`SambaNova ${model}: HTTP ${response.status}`);
        continue;
      }
      const body = await response.json();
      const text = body?.choices?.[0]?.message?.content;
      if (typeof text === "string" && text.trim()) return { text: text.trim(), model };
      logger.warn?.(`SambaNova ${model}: the reply carried no text`);
    } catch (error) {
      // The key must never reach a log line, so only the kind of failure is said.
      logger.warn?.(`SambaNova ${model} did not answer: ${error?.name === "AbortError" ? "timed out" : error?.message || "failed"}`);
    } finally {
      clearTimeout(timer);
    }
  }
  if (spent === models.length) throw new SambanovaSpent("every SambaNova model has used up the day's free requests");
  return null;
}
