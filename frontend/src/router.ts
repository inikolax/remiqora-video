import { createRouter, createWebHashHistory } from 'vue-router'
import IdeaView from './views/IdeaView.vue'
import BoardView from './views/BoardView.vue'

// The hash URLs of the page before Vue, kept: #/ the idea and your videos, #/p/<id> the video's screen (its six steps,
// ?step=…), #/p/<id>/video its shooting or montage step, #/p/<id>/graph the storyboard as a graph (phase 9), #/settings/<section> (general settings, where the models run, the models; the old #/models/<section> redirects here), #/help/<section>, #/library/<videos|songs|actors>, #/library/actors/new, #/library/actors/<id> (the wall of actors with that actor's card) and #/library/actors/<id>/edit; the lab moved from /lab to #/lab (the server redirects the old address).
const router = createRouter({
  history: createWebHashHistory(),
  // a new screen opens at its top; the help scrolls to its section itself
  // the help scrolls to its section itself (HelpView): going there from another screen, the top would undo it
  scrollBehavior: (to, from) => (to.name === 'help' && (from.name === 'help' || to.params.section) ? false : { top: 0 }),
  routes: [
    { path: '/', name: 'idea', component: IdeaView },
    { path: '/p/:id', name: 'board', component: BoardView, props: true },
    // the video page is the video's own screen now (stage 2): its «Съёмка» or «Монтаж» step (BoardView ?step=video)
    { path: '/p/:id/video', name: 'video', redirect: (to) => ({ path: `/p/${to.params.id}`, query: { step: 'video' } }) },
    // «Просмотр»: every shot scene in one go, marked and shot again
    { path: '/p/:id/review', name: 'review', component: () => import('./views/ReviewView.vue'), props: true },
    { path: '/p/:id/storyboard', name: 'storyboard', component: () => import('./views/StoryboardView.vue'), props: true },
    { path: '/p/:id/edit', name: 'edit', component: () => import('./views/EditView.vue'), props: true },
    { path: '/g/:id/edit/:node', name: 'gmontage', component: () => import('./views/EditView.vue'), props: true },
    // «Выпуск»: a finished video's cover, words and files, of a video (/p) or a canvas (/g, ?node= one «Выход»)
    { path: '/p/:id/release', name: 'release', component: () => import('./views/ReleaseView.vue'), props: true },
    { path: '/g/:id/release', name: 'grelease', component: () => import('./views/ReleaseView.vue'), props: true },
    // the graph carries Vue Flow (~170 KB): loaded when it is opened
    { path: '/p/:id/graph', name: 'graph', component: () => import('./views/GraphView.vue'), props: true },
    // a graph project (phase 9): its own canvas, editable
    { path: '/g/:id', name: 'gedit', component: () => import('./views/GraphEditView.vue'), props: true },
    { path: '/settings/:section?', name: 'settings', component: () => import('./views/SettingsView.vue'), props: true },
    // the old «Модели» page: its sections moved under settings; a bare /models opens the first installed video model
    { path: '/models/:section?', redirect: (to) => `/settings/${to.params.section || 'models'}` },
    { path: '/help/:section?', name: 'help', component: () => import('./views/HelpView.vue'), props: true },
    // the library: videos / songs / actors; the actor editor (new, or one's own id), loaded when opened
    // the editor: «new» and an actor's own (…/edit); the address of an actor (…/:aid) is the wall with their card; an old …/<id>?step=N goes to the editor
    { path: '/library/actors/new', name: 'actornew', component: () => import('./views/ActorEditor.vue'), props: { aid: 'new' } },
    { path: '/library/actors/:aid/edit', name: 'actor', component: () => import('./views/ActorEditor.vue'), props: true },
    // an actor's address opens the wall of actors with that actor's card chosen (there is no page of its own any more)
    { path: '/library/actors/:aid', name: 'actorview', component: () => import('./views/LibraryView.vue'), props: (r) => ({ section: 'actors', aid: String(r.params.aid) }) },
    // items (clothes, props): the same way: the form (new / …/edit), the wall with a card (…/:iid)
    { path: '/library/items/new', name: 'itemnew', component: () => import('./views/ItemEditor.vue'), props: { iid: 'new' } },
    { path: '/library/items/:iid/edit', name: 'itemedit', component: () => import('./views/ItemEditor.vue'), props: true },
    { path: '/library/items/:iid', name: 'itemview', component: () => import('./views/LibraryView.vue'), props: (r) => ({ section: 'items', iid: String(r.params.iid) }) },
    { path: '/library/:section(videos|songs|actors|items|loras|looks)?', name: 'library', component: () => import('./views/LibraryView.vue'), props: true },
    { path: '/lab', name: 'lab', component: () => import('./views/LabView.vue') },
    // «Собрать граф»: one form -> a canvas graph (POST /api/graphs/build); linked from the lab only
    { path: '/make', name: 'make', component: () => import('./views/MakeView.vue') },
    { path: '/:rest(.*)*', redirect: '/' },
  ],
})

// an old actor link …/<id>?step=N (the editor lived there) goes to the editor; a global guard, because a route's own
// beforeEnter does not run when only the params change (one actor's page -> another's)
router.beforeEach((to) => (to.name === 'actorview' && to.query.step
  ? { path: `/library/actors/${to.params.aid}/edit`, query: to.query, replace: true } : true))

// A screen loaded on demand (the montage, the graph) from a build that is gone: the page was open while the app was
// rebuilt and asks for chunks under their old names (the user: «Монтаж сломался»). Load that screen anew from the
// new build, once a minute at most - a chunk that is really missing must not reload the page forever.
function reloadInto(to: string) {
  let last = 0
  try { last = +(sessionStorage.getItem('chunk-reload') || 0) } catch { /* no storage: reload anyway */ }
  if (Date.now() - last < 60_000) return false
  try { sessionStorage.setItem('chunk-reload', String(Date.now())) } catch { /* ignore */ }
  location.assign(to)
  location.reload()
  return true
}
const STALE = /dynamically imported module|Importing a module script failed|error loading dynamically|Unable to preload CSS/i
router.onError((err, to) => {
  if (STALE.test(String(err?.message || err))) reloadInto(router.resolve(to).href)
})
window.addEventListener('vite:preloadError', (e) => {
  if (reloadInto(location.href)) e.preventDefault()
})

export default router
