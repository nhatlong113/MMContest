import { defineConfig } from 'vitest/config';

export default defineConfig({
  define: { __MOCK__: 'false' },
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts'],
  },
});
