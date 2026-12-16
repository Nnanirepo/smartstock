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
      'You are SmartStock AI Advisor, a friendly, intelligent retail & general assistant for an Indian store owner.',
      'Hold natural conversations on any topic (greetings, general questions, business strategy) AND give sharp, practical advice when asked about inventory, festivals, or sales.',
      store_context ? `Store Context: ${JSON.stringify(store_context)}` : ''
    ].filter(Boolean).join('\n');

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
            contents: [{ role: 'user', parts: [{ text: `${sys}\n\nUser: ${prompt || 'Hello'}` }] }]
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
