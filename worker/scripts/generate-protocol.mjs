import { readFileSync, writeFileSync } from 'node:fs';
import { compile } from 'json-schema-to-typescript';

const source = JSON.parse(readFileSync(new URL('../../protocol/bridge.schema.json', import.meta.url), 'utf8'));
// 生成器不支持 if/then；仅在生成输入中展开等价分支，校验仍使用原始 Schema。
for (const definition of Object.values(source.$defs)) {
  if (definition.allOf && (definition.properties.action || definition.properties.event)) {
    const branches = definition.allOf.map((branch) => ({
      type: 'object',
      additionalProperties: false,
      required: definition.required,
      properties: { ...definition.properties, ...branch.if.properties, ...branch.then.properties }
    }));
    const discriminator = definition.properties.action ? 'action' : 'event';
    const covered = new Set(branches.flatMap((branch) => branch.properties[discriminator].enum ?? [branch.properties[discriminator].const]));
    const remaining = definition.properties[discriminator].enum.filter((value) => !covered.has(value));
    if (remaining.length) branches.push({ type: 'object', additionalProperties: false, required: definition.required, properties: { ...definition.properties, [discriminator]: { enum: remaining } } });
    delete definition.allOf;
    delete definition.type;
    delete definition.additionalProperties;
    delete definition.required;
    delete definition.properties;
    definition.oneOf = branches;
  }
  else if (definition.allOf) delete definition.allOf;
}
const response = source.$defs.response;
response.oneOf = response.oneOf.map((branch) => ({
  type: 'object',
  additionalProperties: false,
  required: [...response.required, ...branch.required],
  properties: Object.fromEntries(Object.entries({ ...response.properties, ...branch.properties }).filter(([key]) => !branch.not.required.includes(key)))
}));
delete response.type;
delete response.additionalProperties;
delete response.required;
delete response.properties;
const generated = await compile(source, 'MaiCraftBridge', {
  bannerComment: '/* 此文件由 protocol/bridge.schema.json 自动生成，请勿手动编辑。 */',
  unreachableDefinitions: true,
  ignoreMinAndMaxItems: true,
  unknownAny: true
});
const output = generated.replace(/\/\*\*[\s\S]*?\*\//g, '').replace(/\n{3,}/g, '\n\n');
const destination = new URL('../src/generated/protocol.ts', import.meta.url);
if (process.argv.includes('--check')) {
  if (readFileSync(destination, 'utf8') !== output) {
    process.stderr.write('协议类型生成文件与 JSON Schema 不一致\n');
    process.exitCode = 1;
  }
} else {
  writeFileSync(destination, output);
}
