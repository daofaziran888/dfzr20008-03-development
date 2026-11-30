import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import CleanFollowView from '@/views/CleanFollowView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 清洁回访有独立的受理/补做/结清工作台，使用专用视图
    { path: '/clean_follow', name: 'clean-follow', component: CleanFollowView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
