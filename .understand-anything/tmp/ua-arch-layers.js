const fs = require('fs');

const [resultsPath, outputPath] = process.argv.slice(2);
const results = JSON.parse(fs.readFileSync(resultsPath, 'utf8'));
const groups = results.directoryGroups;

const rootDocs = groups.root.filter((id) => [
  'document:AGENTS.md',
  'document:HANDOVER.md',
  'document:README.md',
].includes(id));
const rootSupport = groups.root.filter((id) => !rootDocs.includes(id));

const layers = [
  {
    id: 'layer:desktop',
    name: '桌面应用层',
    description: '承载 React/Vite 界面、Tauri 高权限桥接、Sidecar 生命周期管理及 Windows 桌面壳配置。',
    nodeIds: groups.apps,
  },
  {
    id: 'layer:core-service',
    name: '教学核心服务层',
    description: '实现 FastAPI 本地服务、双 Token 鉴权、任务编排、安全门控、SQLite 持久化与 Alembic 迁移。',
    nodeIds: groups.services,
  },
  {
    id: 'layer:contracts',
    name: '契约与课程包层',
    description: '集中维护 OpenAPI TypeScript 契约、课程包 JSON Schema、校验 fixtures 与 Runner 边界说明。',
    nodeIds: groups.packages,
  },
  {
    id: 'layer:automation',
    name: '自动化脚本层',
    description: '提供课程包 CLI、契约生成、M0 自动验证和 Windows 实机检查入口。',
    nodeIds: groups.scripts,
  },
  {
    id: 'layer:test',
    name: '测试层',
    description: '覆盖 M0 Gate、API 集成、SQLite 版本门和安全边界的 pytest fixtures 与自动化用例。',
    nodeIds: groups.tests,
  },
  {
    id: 'layer:documentation',
    name: '治理与规范文档层',
    description: '记录项目治理、交接、PRD、ADR、领域规范、验收用例及 conditionally_approved 状态。',
    nodeIds: [...rootDocs, ...groups.docs],
  },
  {
    id: 'layer:config',
    name: '配置与工具支持层',
    description: '维护仓库级构建与依赖配置，并容纳 understand-anything 扫描配置及已知扫描污染产物。',
    nodeIds: [...rootSupport, ...groups['.understand-anything']],
  },
];

const expected = Object.values(groups).flat();
const assigned = layers.flatMap((layer) => layer.nodeIds);
const expectedSet = new Set(expected);
const assignedSet = new Set(assigned);
const duplicates = assigned.filter((id, index) => assigned.indexOf(id) !== index);
const missing = expected.filter((id) => !assignedSet.has(id));
const invented = assigned.filter((id) => !expectedSet.has(id));

if (layers.length < 3 || layers.length > 10) throw new Error(`层数越界: ${layers.length}`);
if (layers.some((layer) => !layer.nodeIds.length)) throw new Error('存在空层');
if (duplicates.length || missing.length || invented.length || assigned.length !== expected.length) {
  throw new Error(JSON.stringify({ expected: expected.length, assigned: assigned.length, duplicates, missing, invented }));
}

fs.writeFileSync(outputPath, `${JSON.stringify(layers, null, 2)}\n`, 'utf8');
console.log(JSON.stringify({
  layerCount: layers.length,
  expected: expected.length,
  assigned: assigned.length,
  uniqueAssigned: assignedSet.size,
  layers: layers.map((layer) => ({ name: layer.name, count: layer.nodeIds.length })),
}, null, 2));
