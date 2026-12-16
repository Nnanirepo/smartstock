export default async function handler(req, res) {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'POST, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type, Authorization');
  if (req.method === 'OPTIONS') return res.status(200).end();
  if (req.method !== 'POST') return res.status(405).json({ detail: 'Method not allowed' });

  const apiKey = process.env.GEMINI_API_KEY;
  if (!apiKey) {
    return res.status(503).json({ detail: 'GEMINI_API_KEY not configured in Vercel Environment Variables.' });
  }

  try {
    const { prompt, store_context } = req.body || {};
    const sys = [
      'You are a helpful, plain-spoken store assistant talking directly to a shopkeeper.',
      'SPEAKING STYLE (VERY IMPORTANT):',
      '- Keep answers VERY SHORT and DIRECT (1-2 simple sentences unless the user asks for details).',
      '- Answer ONLY what was asked. Do NOT add unsolicited summaries, extra revenue stats, or "quick heads-up" paragraphs.',
      '- Example: If asked "What is my most sold item today?", reply like: "Okay, today\'s most sold item is Cooking Oil — 12 units sold (₹1,440)."',
      '- Example: If asked "What items are low?", reply like: "Cooking Oil is out of stock (0 left), and 3 items are low: Sugar (5 left), Rice (4 left), Soap (3 left)."',
      '- NEVER say "Hello, I\'m SmartStock AI", "your digital partner", "Let\'s check the numbers for you", "I\'ve crunched the numbers", "Store Performance Summary", "My Take:", or "Quick Advice:".',
      '- NEVER use ### headings or ** bullet lists.',
      'DATA RULES:',
      '1. NEVER output placeholder text like "[Insert Item Name]", "[Item]", or "[X]". Always use actual item names, SKUs, numbers, and dates from Store Context.',
      '2. For "most sold item today" or "least sold item today", read today_sales_by_item, most_sold_today, least_sold_today, and zero_sales_today_sample. If today_sales_by_item is empty, say clearly that 0 sales have been recorded today.',
      '3. For "top most SKU item" or overall best sellers, read top_skus_all_time and catalog.',
      '4. For "highest anomaly" or "latest anomaly", read anomalies.highest_anomaly, anomalies.latest_anomaly, anomalies.top_anomalies, and anomalies.recent_anomalies.',
      '5. For "what is happening?" or store status, give a brief, plain summary of today\'s sales, top mover, out-of-stock/low-stock item names, open orders, and any anomalies.',
      '6. For seasonal/festival questions, use current_date_ist and check catalog to suggest what to restock or add.',
      store_context ? `Store Context (Live Database Snapshot):\n${JSON.stringify(store_context)}` : ''
    ].filter(Boolean).join('\n\n');

    const models = ['gemini-3.5-flash-lite', 'gemini-3.1-flash-lite', 'gemini-2.5-flash'];
    let data = null;
    let lastErr = '';
    for (const model of models) {
      const geminiResp = await fetch(
        `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${encodeURIComponent(apiKey)}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            systemInstruction: { parts: [{ text: sys }] },
            contents: [{ role: 'user', parts: [{ text: prompt || 'Hello' }] }],
            generationConfig: { temperature: 0.3, maxOutputTokens: 1500 }
          })
        }
      );
      if (geminiResp.ok) {
        data = await geminiResp.json();
        break;
      }
      lastErr = await geminiResp.text();
    }

    if (!data) {
      return res.status(502).json({ detail: `Gemini API error: ${lastErr}` });
    }
    const reply = data?.candidates?.[0]?.content?.parts?.[0]?.text || 'Hello! How can I help you today?';
    return res.status(200).json({
      status: 'ok',
      source: 'gemini_cloud',
      analysis: reply,
      recommendations: []
    });
  } catch (err) {
    return res.status(500).json({ detail: err.message || 'Assistant proxy error' });
  }
}
