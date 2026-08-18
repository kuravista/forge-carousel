module.exports = {
  apps: [
    {
      name: 'carousel-forge-api',
      script: 'python3 -m uvicorn main:app --host 127.0.0.1 --port 8040',
      cwd: '/openclaw/hermes/agents/sunday/projects/carousel-forge/api',
      env: {
        OPENROUTER_API_KEY: process.env.OPENROUTER_API_KEY,
      },
    },
    {
      name: 'carousel-forge-worker',
      script: 'python3 carousel_worker.py',
      cwd: '/openclaw/hermes/agents/sunday/projects/carousel-forge/worker',
      env: {
        OPENROUTER_API_KEY: process.env.OPENROUTER_API_KEY,
      },
    },
  ],
};
