// Keep compressed GLB/glTF support on the same host as the app.
import { copyFile, mkdir } from "node:fs/promises";
import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const three = resolve(dirname(require.resolve("three")), "..");
const output = fileURLToPath(new URL("../public/model-decoders/", import.meta.url));
for (const [source, target] of [
  ["examples/jsm/libs/draco/gltf/draco_wasm_wrapper.js", "draco/draco_wasm_wrapper.js"],
  ["examples/jsm/libs/draco/gltf/draco_decoder.wasm", "draco/draco_decoder.wasm"],
  ["examples/jsm/libs/draco/gltf/draco_decoder.js", "draco/draco_decoder.js"],
  ["examples/jsm/libs/basis/basis_transcoder.js", "basis/basis_transcoder.js"],
  ["examples/jsm/libs/basis/basis_transcoder.wasm", "basis/basis_transcoder.wasm"],
  ["examples/jsm/libs/meshopt_decoder.module.js", "meshopt_decoder.js"],
  ["LICENSE", "THREE-LICENSE.txt"],
]) {
  const destination = resolve(output, target);
  await mkdir(dirname(destination), { recursive: true });
  await copyFile(resolve(three, source), destination);
}
