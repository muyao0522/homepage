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
  const historyApiTarget = env.VITE_HISTORY_API_TARGET

  const proxy: Record<string, { target: string; changeOrigin: boolean }> = {}
  // Agent B 是独立服务时，优先走更具体的路径；未配置则复用 /api 代理。
  if (agentBApiTarget) {
    proxy['/api/agent-b'] = { target: agentBApiTarget, changeOrigin: true }
  }
  if (historyApiTarget) {
    proxy['^/api/opportunities(/[^/]+/analysis)?([?]|$)'] = {
      target: historyApiTarget,
      changeOrigin: true,
    }
    proxy['^/api/cases/[^/]+/(analysis|visits)([?]|$)'] = {
      target: historyApiTarget,
      changeOrigin: true,
    }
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
