import { join } from 'node:path';

export default function setup() {
  process.env['DATA_DIR'] = join(process.cwd(), 'data');
  process.env['NODE_ENV'] = 'test';
  process.env['LOG_LEVEL'] = 'error';
}
