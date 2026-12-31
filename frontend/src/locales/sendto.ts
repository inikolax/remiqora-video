// «Отправить в другой инструмент» (components/SendTo.vue, lib/sendTo.ts) and the global search (components/SearchSheet.vue).
export default {
  ru: {
    group: 'Отправить в другой инструмент', idea: 'В идею', lab: 'В лабораторию',
    ideaTitle: 'Новый ролик с этим кадром: он встанет фото на главной — героем или первым кадром',
    labTitle: 'Снять сцену с этого кадра: он встанет первым кадром в Лаборатории',
    frameTitle: 'Кадр, на котором стоит плеер', noFrame: 'Кадра нет: ролик ещё не загрузился', failed: 'Не получилось отправить кадр: {msg}',
    gotIdea: 'Кадр добавлен как фото — допишите идею', gotLab: 'Кадр стал первым кадром сцены',
    // the global search
    search: 'Поиск', searchTitle: 'Найти ролик, актёра, песню или команду (Ctrl+K)', ph: 'Ролик, актёр, песня или команда…',
    close: 'Закрыть', cancel: 'Отмена', loading: 'Собираю списки…', none: 'Ничего не нашлось по «{q}»',
    recent: 'Недавние ролики', more: 'ещё {n} — открыть раздел',
    g: { videos: 'Ролики', actors: 'Актёры', items: 'Предметы', loras: 'LoRA', songs: 'Песни' },
    keys: '↑↓ — выбрать · Enter — открыть · Esc — закрыть', results: '{n} результат | {n} результата | {n} результатов',
    unsorted: 'не разобрана', lyrics: 'есть слова',
  },
  en: {
    group: 'Send to another tool', idea: 'To an idea', lab: 'To the lab',
    ideaTitle: 'A new video from this frame: it becomes the photo on the home - the hero or the first frame',
    labTitle: 'Shoot a scene from this frame: it becomes the start frame in the Lab',
    frameTitle: 'The frame the player is on', noFrame: 'No frame: the video has not loaded yet', failed: 'Could not send the frame: {msg}',
    gotIdea: 'The frame is the photo now - write the idea', gotLab: "The frame is the scene's start frame now",
    // the global search
    search: 'Search', searchTitle: 'Find a video, actor, song or command (Ctrl+K)', ph: 'A video, actor, song or command…',
    close: 'Close', cancel: 'Cancel', loading: 'Gathering the lists…', none: 'Nothing found for «{q}»',
    recent: 'Recent videos', more: '{n} more - open the section',
    g: { videos: 'Videos', actors: 'Actors', items: 'Items', loras: 'LoRA', songs: 'Songs' },
    keys: '↑↓ - pick · Enter - open · Esc - close', results: '{n} result | {n} results',
    unsorted: 'not sorted', lyrics: 'has words',
  },
}
