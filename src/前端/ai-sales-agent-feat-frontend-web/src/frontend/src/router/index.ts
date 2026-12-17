import { createRouter, createWebHistory } from 'vue-router'
import AppShell from '@/layouts/AppShell.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      component: AppShell,
      children: [
        { path: '', redirect: '/chat' },
        {
          path: 'chat',
          name: 'chat',
          component: () => import('@/features/chat/ChatView.vue'),
        },
        {
          path: 'chat/:sessionId',
          name: 'chat-session',
          component: () => import('@/features/chat/ChatView.vue'),
        },
        {
          path: 'workbench',
          redirect: '/opportunities',
        },
        {
          path: 'opportunities',
          name: 'opportunities',
          component: () => import('@/features/opportunity/OpportunityListView.vue'),
        },
        {
          path: 'cases/new',
          name: 'case-new',
          component: () => import('@/features/case-input/CaseInputView.vue'),
        },
        {
          path: 'opportunities/:caseId/visits',
          name: 'visit-manage',
          component: () => import('@/features/visit-manage/VisitManageView.vue'),
        },
        {
          path: 'opportunities/:caseId/visits/new',
          name: 'visit-new',
          component: () => import('@/features/visit-input/VisitInputView.vue'),
        },
        {
          path: 'opportunities/:caseId/visits/:seq/edit',
          name: 'visit-edit',
          component: () => import('@/features/visit-input/VisitInputView.vue'),
        },
        {
          path: 'opportunities/:caseId',
          component: () => import('@/features/opportunity/DetailLayout.vue'),
          children: [
            {
              path: '',
              redirect: (to) => `/opportunities/${String(to.params.caseId)}/risks`,
            },
            {
              path: 'evidence',
              name: 'evidence',
              component: () => import('@/features/evidence/EvidenceView.vue'),
            },
            {
              path: 'risks',
              name: 'risks',
              component: () => import('@/features/risk/RiskView.vue'),
            },
            {
              path: 'strategy',
              name: 'strategy',
              component: () => import('@/features/strategy/StrategyView.vue'),
            },
            {
              path: 'scenario',
              name: 'scenario',
              component: () => import('@/features/scenario/ScenarioView.vue'),
            },
            {
              path: 'timeline',
              name: 'timeline',
              component: () => import('@/features/timeline/TimelineView.vue'),
            },
            {
              path: 'outcome',
              name: 'outcome',
              component: () => import('@/features/outcome/OutcomeView.vue'),
            },
            {
              path: 'trajectory',
              name: 'trajectory',
              component: () => import('@/features/trajectory/TrajectoryView.vue'),
            },
          ],
        },
        {
          path: 'visits',
          name: 'visits',
          component: () => import('@/features/visits/VisitsView.vue'),
        },
        {
          path: 'settings/models',
          name: 'model-settings',
          component: () => import('@/features/settings/ModelSettingsView.vue'),
        },
        {
          path: ':pathMatch(.*)*',
          name: 'not-found',
          component: () => import('@/features/NotFoundView.vue'),
        },
      ],
    },
  ],
  scrollBehavior: () => ({ top: 0 }),
})

export default router
