import { PGlite } from '@electric-sql/pglite';
import { PGLiteSocketServer } from '@electric-sql/pglite-socket';

const port = Number(process.env.PG_PORT || 54329);
const host = process.env.PG_HOST || '127.0.0.1';
const dataDir = process.env.PG_DATA_DIR || 'memory://';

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
  });

  await server.start();
  // Emit a deterministic readiness marker for parent test/dev harnesses
  console.log(`PGLITE_READY host=${host} port=${port} dataDir=${dataDir}`);

  const shutdown = async () => {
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
  console.error('PGLITE_ERROR', err);
  process.exit(1);
});
