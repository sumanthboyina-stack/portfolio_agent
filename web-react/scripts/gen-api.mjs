// Regenerate the typed API schema: dump the FastAPI OpenAPI document (ENV=dev serves it; here we only call app.openapi()), then run
// openapi-typescript on it. The generated src/api/schema.d.ts is committed so typecheck needs no Python.
import { execFileSync } from 'node:child_process';
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '..', '..');
const py = process.env.PYTHON ?? resolve(root, '.venv/bin/python');
const code = [
  'import json, os',
  "os.environ.setdefault('ENV', 'dev')",
  'from api.main import create_app',
  'from api.settings import Settings',
  "app = create_app(Settings(env='dev', allowed_hosts=['localhost'], allowed_origins=['http://localhost:5173']))",
  'print(json.dumps(app.openapi()))',
].join('\n');
const spec = execFileSync(py, ['-c', code], { cwd: root, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });
const out = resolve(here, '..', 'src', 'api');
mkdirSync(out, { recursive: true });
const jsonPath = resolve(out, 'openapi.json');
writeFileSync(jsonPath, JSON.stringify(JSON.parse(spec), null, 2) + '\n');
// Format like the committed file (the repo's Prettier config) so regeneration is byte-reproducible and CI's `git diff --exit-code` is meaningful.
execFileSync('npx', ['prettier', '--write', jsonPath], { stdio: 'inherit' });
execFileSync('npx', ['openapi-typescript', jsonPath, '-o', resolve(out, 'schema.d.ts')], { stdio: 'inherit' });
console.log('wrote src/api/openapi.json and src/api/schema.d.ts');
