import { fileURLToPath } from "node:url";
import { indexProject } from "fullerenes-core";

const root = fileURLToPath(new URL("../", import.meta.url));
const result = await indexProject(root, { incremental: true });

console.log(`Fullerenes: ${result.filesIndexed} indexed, ${result.filesSkipped} unchanged, ${result.nodesAdded} nodes added.`);
for (const error of result.errors) {
  console.error(`${error.file}: ${error.message}`);
}
if (result.errors.length > 0) {
  process.exitCode = 1;
}
