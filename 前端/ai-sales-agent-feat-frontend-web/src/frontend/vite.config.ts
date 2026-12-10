import { fileURLToPath, URL } from 'node:url'
import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import AutoImport from 'unplugin-auto-import/vite'
import Components from 'unplugin-vue-components/vite'
import { ElementPlusResolver } from 'unplugin-vue-components/resolvers'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const riskApiTarget = env.VITE_RISK_API_TARGET || 'http://127.0.0.1:8787'
  const agentBApiTarget = env.VITE_AGENT_B_API_TARGET || ''
  const dbApiTarget = env.VITE_DB_API_TARGET || 'http://127.0.0.1:8790'

  const proxy: Record<
    string,
    { target: string; changeOrigin: boolean; rewrite?: (path: string) => string }
  > = {}
  // Agent B 是独立服务时，优先走更具体的路径；未配置则复用 /api 代理。
  if (agentBApiTarget) {
    proxy['/api/agent-b'] = { target: agentBApiTarget, changeOrigin: true }
  }
  // 数据库接口（商机/拜访/分析）走独立前缀，避免与 Agent A 的 /api/cases 冲突
  proxy['/db-api'] = {
    target: dbApiTarget,
    changeOrigin: true,
    rewrite: (path) => path.replace(/^\/db-api/, '/api'),
  }
  proxy['/api'] = { target: riskApiTarget, changeOrigin: true }

  return {
    plugins: [
      vue(),
      AutoImport({
        resolvers: [ElementPlusResolver()],
        dts: 'src/auto-imports.d.ts',
      }),
      Components({
        resolvers: [ElementPlusResolver()],
        dts: 'src/components.d.ts',
      }),
    ],
    resolve: {
      alias: {
        '@': fileURLToPath(new URL('./src', import.meta.url)),
      },
    },
    server: {
      port: 5173,
      proxy,
    },
  }
})
