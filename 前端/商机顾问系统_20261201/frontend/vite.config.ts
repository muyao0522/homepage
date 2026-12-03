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
  const chatApiTarget = env.VITE_CHAT_BACKEND_TARGET || 'http://127.0.0.1:8788'
  const historyApiTarget = env.VITE_HISTORY_API_TARGET || 'http://127.0.0.1:8790'

  const proxy: Record<string, { target: string; changeOrigin: boolean; rewrite?: (path: string) => string }> = {}
  // 数据库历史接口（PostgreSQL）：/api/history/* -> 8790/api/*
  proxy['/api/history'] = {
    target: historyApiTarget,
    changeOrigin: true,
    rewrite: (path) => path.replace(/^\/api\/history/, '/api'),
  }
  // Agent B 是独立服务时，优先走更具体的路径；未配置则复用 /api 代理。
  if (agentBApiTarget) {
    proxy['/api/agent-b'] = { target: agentBApiTarget, changeOrigin: true }
  }
  // 对话编排后端独立部署，路径比 /api 更具体，需排在其前面。
  proxy['/api/chat'] = { target: chatApiTarget, changeOrigin: true }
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
