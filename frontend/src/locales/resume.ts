// The autopilot's promises, its stops and «Продолжить» by fact (lib/resume.ts, components/LeftAsk.vue, project/StoryStop.vue).
export default {
  ru: {
    near: '≈ {t}', about: 'примерно {t}', spare: 'с запасом на дубли ≈ {t}', ready: 'готово к {at}',
    past: 'Обещали {p} — вышло {a}', pastSame: 'Вышло {a}, как и обещали',
    // «Продолжить»: what is made again
    title: 'Сначала обновлю устаревшее', lead: 'С прошлого раза кое-что изменилось. Вот что сделаю:',
    places: 'перерисую {n} место | перерисую {n} места | перерисую {n} мест',
    redraw: 'перерисую {n} первый кадр | перерисую {n} первых кадра | перерисую {n} первых кадров',
    frames: 'нарисую {n} первый кадр | нарисую {n} первых кадра | нарисую {n} первых кадров',
    reshoot: 'пересниму {n} сцену | пересниму {n} сцены | пересниму {n} сцен',
    shoot: 'сниму ещё {n} сцену | сниму ещё {n} сцены | сниму ещё {n} сцен',
    montage: 'соберу ролик заново', scenes: 'сцены {list}',
    hero: 'Портрет героя старше его описания. Сам я портрет не трогаю: его меняют в «Составе».',
    unwritten: '{n} сцена ещё не написана | {n} сцены ещё не написаны | {n} сцен ещё не написаны',
    kept: 'Прежние дубли останутся.', cancel: 'Отмена', go: 'Продолжить',
    // «Раскадровка»
    story: {
      title: 'Раскадровка готова, студия ждёт вас',
      text: 'Кадры нарисованы, съёмка ещё не начата. Посмотрите и поправьте что нужно — ждать буду сколько угодно.',
      time: 'Съёмка: {t}.', open: 'Открыть раскадровку', trial: 'Пробная сцена · ≈ {t}', trialTitle: 'Снять одну сцену так, как снимется весь ролик. При съёмке она возьмётся из кэша',
      trialDone: 'Пробная сцена {n}', trialRun: 'Пробная сцена снимается…', look: 'Сменить вид',
      lookNote: 'Кадры перерисуются в новом виде, и раскадровка откроется снова.', lookGo: 'Перерисовать кадры',
    },
    // the scenes that could not be shot
    failH: 'Сняты {k} из {n}', failText: 'Не снята сцена {list}: {why} | Не сняты сцены {list}: {why} | Не сняты сцены {list}: {why}',
    failStill: 'Песня не сбилась: на их месте стоят неподвижные кадры.', failCut: 'Ролик собран без них.', failGo: 'Переснять эти',
    // what the studio went on without
    without: 'Студия пошла дальше без этого',
    note: { script: 'Слова песни', extend: 'Фото под формат ролика', faces: 'Проверка лиц' },
    openWait: 'Посмотреть',
  },
  en: {
    near: '≈ {t}', about: 'roughly {t}', spare: 'with retakes ≈ {t}', ready: 'ready by {at}',
    past: 'Promised {p}, took {a}', pastSame: 'Took {a}, as promised',
    title: 'First I update what is out of date', lead: 'Something has changed since the last time. Here is what I do:',
    places: 'redraw {n} place | redraw {n} places',
    redraw: 'redraw {n} first frame | redraw {n} first frames',
    frames: 'draw {n} first frame | draw {n} first frames',
    reshoot: 'reshoot {n} scene | reshoot {n} scenes',
    shoot: 'shoot {n} more scene | shoot {n} more scenes',
    montage: 'build the video again', scenes: 'scenes {list}',
    hero: "The hero's portrait is older than the description. I do not touch portraits myself: change it in «Cast».",
    unwritten: '{n} scene is not written yet | {n} scenes are not written yet',
    kept: 'The earlier takes stay.', cancel: 'Cancel', go: 'Continue',
    story: {
      title: 'The storyboard is ready and waits for you',
      text: 'The frames are drawn, nothing is shot yet. Look through it and change what you like: I wait as long as it takes.',
      time: 'Shooting: {t}.', open: 'Open the storyboard', trial: 'Trial scene · ≈ {t}', trialTitle: 'Shoot one scene exactly as the whole video will be. The shooting then takes it from the cache',
      trialDone: 'Trial scene {n}', trialRun: 'Shooting the trial scene…', look: 'Change the look',
      lookNote: 'The frames are redrawn in the new look and the storyboard opens again.', lookGo: 'Redraw the frames',
    },
    failH: '{k} of {n} shot', failText: 'Scene {list} is not shot: {why} | Scenes {list} are not shot: {why}',
    failStill: 'The song keeps its time: still frames stand in their places.', failCut: 'The video is built without them.', failGo: 'Reshoot these',
    without: 'The studio went on without this',
    note: { script: "The song's words", extend: "The photo in the video's format", faces: 'The face check' },
    openWait: 'Take a look',
  },
}
