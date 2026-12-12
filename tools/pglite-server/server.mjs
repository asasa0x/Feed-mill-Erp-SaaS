import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { PGlite } from '@electric-sql/pglite';
import { PGLiteSocketServer } from '@electric-sql/pglite-socket';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const port = Number(process.env.PG_PORT || 54329);
const host = process.env.PG_HOST || '127.0.0.1';
const rawDataDir = (process.env.PG_DATA_DIR || 'memory://').trim();
const dataDir =
  rawDataDir && rawDataDir !== 'memory://'
    ? path.resolve(__dirname, rawDataDir)
    : 'memory://';
const maxConnections = Math.max(2, Number(process.env.PG_MAX_CONNECTIONS || 20));

async function main() {
  const opts = {
    initialMemory: 128 * 1024 * 1024,
  };
  const db =
    dataDir && dataDir !== 'memory://'
      ? new PGlite(dataDir, opts)
      : new PGlite(opts);
  await db.waitReady;

  const server = new PGLiteSocketServer({
    db,
    port,
    host,
    maxConnections,
  });

  server.addEventListener('error', (event) => {
    const err = event?.detail;
    if (err && err.code !== 'ECONNRESET') {
      console.error('PGLITE_SOCKET_ERROR', err.message || err);
    }
  });

  await server.start();
  // Emit a deterministic readiness marker for parent test/dev harnesses
  console.log(
    `PGLITE_READY host=${host} port=${port} maxConnections=${maxConnections} dataDir=${dataDir}`
  );

  let shuttingDown = false;
  const shutdown = async () => {
    if (shuttingDown) return;
    shuttingDown = true;
    try {
      await server.stop();
      await db.close();
    } catch {
      // ignore cleanup errors
    }
    process.exit(0);
  };

  process.on('SIGINT', shutdown);
  process.on('SIGTERM', shutdown);
}

main().catch((err) => {
  if (err && err.code === 'EADDRINUSE') {
    console.error(
      `PGLITE_ERROR Port ${host}:${port} is already in use. Stop the existing process before restarting.`
    );
  } else {
    console.error('PGLITE_ERROR', err);
  }
  process.exit(1);
});
