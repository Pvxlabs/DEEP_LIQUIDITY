import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    globals: true,
    // 引擎逻辑会触碰演出层（announce/fx/log），故用 jsdom 提供 document。
    // 纯数学逻辑同样在此环境下运行，行为不受影响。
    environment: 'jsdom',
    setupFiles: ['tests/setup.ts'],
    include: ['tests/**/*.test.ts'],
    coverage: {
      provider: 'v8',
      reporter: ['text', 'html'],
      // 覆盖率聚焦纯逻辑域（SPEC §4：engine/skills/live ≥80%）。
      include: ['src/engine/**', 'src/skills/**', 'src/live/flow.ts'],
    },
  },
});
