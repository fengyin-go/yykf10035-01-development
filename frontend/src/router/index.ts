import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import TakeoffDeskView from '@/views/TakeoffDeskView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/takeoff_check', name: 'takeoff-check', component: TakeoffDeskView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
