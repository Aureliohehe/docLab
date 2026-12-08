import { rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, basename } from 'node:path'

export default function teardown() {
  const root = process.env.DOCLAB_TEST_DATA
  if (root && dirname(root) === tmpdir() && basename(root).startsWith('doclab-e2e-')) {
    rmSync(root, { recursive: true, force: true })
  }
}
