const scenario = process.env.MAICRAFT_TEST_MICROSOFT_FETCH;

globalThis.fetch = async (input) => {
  if (Object.keys(process.env).some((name) => /^(?:https?_proxy|all_proxy|no_proxy|node_use_env_proxy|debug)$/i.test(name))) {
    throw new Error('proxy environment was not cleared');
  }
  console.warn('acceptance-secret-value');
  console.error('acceptance-secret-value');
  const url = new URL(String(input));
  if (url.hostname !== 'login.live.com') throw new Error('unexpected endpoint');
  if (url.pathname === '/oauth20_connect.srf') {
    if (scenario === 'request-failure') throw new Error('acceptance-secret-value');
    return Response.json({
      device_code: 'acceptance-secret-value',
      user_code: scenario === 'invalid-code' ? 'acceptance-secret-value' : 'TEST-CODE',
      verification_uri: 'https://www.microsoft.com/link', expires_in: 900, interval: 1
    });
  }
  if (scenario === 'denied') return Response.json({ error: 'access_denied', error_description: 'acceptance-secret-value' }, { status: 400 });
  return Response.json({ error: 'authorization_pending', error_description: 'acceptance-secret-value' });
};

export {};
