import { defineConfig } from 'vite';

// M1: 纯前端静态站点，零额外依赖。
export default defineConfig({
  root: '.',
  build: {
    target: 'es2020',
    outDir: 'dist',
    sourcemap: true,
  },
});
