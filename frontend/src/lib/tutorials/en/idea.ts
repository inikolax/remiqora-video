// «A video from an idea»: the main path by clicks - the idea, the storyboard, the draft, the final
import { scenario, steps, step, go, see, tip, meta, GROUP_EN } from '../kit'

export default scenario('idea', 'A video from an idea',
  'A couple of sentences in your language turn into a storyboard, a draft video and a final. This is the studio\'s main path, step by step and button by button.',
  meta('For a 30 s video: the writer takes 20–30 s, a draft on H3 about 10 min, on LTX 3.5–4. You need the chosen model\'s weights and the writer.')
  + steps(
    step('Open the home screen',
      '<p>Click the logo in the header. One form, «What are we shooting?»; to the right of the title is the «Simple | Pro» switch. The model and quality show in «Pro».</p>'
      + go('/', 'Open the home screen')),
    step('Write the idea',
      'The big field: who, where, what happens and how it ends. «A girl in a red coat walks along a night embankment in the rain, stops by a street lamp and smiles» is better than «a girl takes an evening walk»: place, light, weather, clothes and an ending give coherent scenes.'),
    step('Set the format, length and model',
      '«How it looks»: «Format» is 16:9, 9:16 or 1:1; «Length» goes from 15 s to 10 min (scenes of 5 s on H3 and WAN, 10 s on LTX). In «Pro», «Model»: H3 and LTX with sound and lines, WAN without sound; and «Quality», «Draft» for a try.'),
    step('Choose the look and the hero',
      '<p>«Look» is how the picture looks (Live cinema, Anime, Golden hour…), «Studio decides» picks by the idea; the delivery is in the same window. A hero can be taken with the «Hero» button (an actor, a photo or words); without one the writer invents them.</p>'
      + '<p>«Photo» is optional: «hero» takes the face from it, «first frame» starts the video with this picture.</p>'),
    step('Click «Make the video»',
      'The video’s screen opens: a ribbon of six steps. To see the scenes before shooting, choose «at every step» in «Stop and ask me»: after «Script» the studio waits until you press «Next».',
      'While the writer writes, the status line shows a green dot.'),
    step('Go through the scenes',
      '<p>The «Script» step: scenes read as sentences, any word can be clicked and changed; «in detail» opens the whole scene. Edited «What happens»? Click «Update the prompt». The other unpinned ones can be rewritten at once with «Rewrite the unpinned».</p>'
      + '<p>A «check» mark is what the code considers a mistake. It is advice, not a ban.</p>'),
    step('Shoot a draft',
      '«Quality» in the video’s line → «Draft», then the main button. The «Shooting» step shows the scenes: «step 5/8», «from cache», «waiting for frame».',
      'You can close the page: shooting runs in the queue, and the video is saved into the project.'),
    step('Take the video or shoot the final',
      'The «Montage» step: «Download MP4» and «Open folder»; «Open the montage» for trimming and transitions. The final shoots the same scenes with the same seeds, larger and sharper.'),
  )
  + tip('Draft first, then edits, then «Shoot final»: an edited scene is reshot together with the continuations after it, the rest come from the cache.')
  + `<p class="note">Next: ${see('start', 'From idea to video')} — the same path on one example, with the prompt explained · ${see('tut-hero', 'Your own hero')} · ${see('tut-final', 'Final: 1080p, 4K, HDR, 48 fps')}</p>`, GROUP_EN)
