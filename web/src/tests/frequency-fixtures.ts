// Invented dummy text only: no song title, word or count here comes from a real
// song, so the tests cannot carry lyrics into the repository.

export const dummySong = {
  title: "ダミー曲一",
  credit: "日向坂46",
  release: "ダミー作品一",
};

export const dummyUnit = {
  kind: "group" as const,
  id: "hinatazaka46",
  name: "ダミー単位一",
  songs: [dummySong],
};

export const dummyWords = [
  { word: "ダミー語一", count: 5 },
  { word: "ダミー語二", count: 3 },
  { word: "ダミー語三", count: 3 },
];

export const dummyStats = { songs: 7, tokens: 4321, types: 123, missing: 2 };

export const dummyFrequency = {
  unit: dummyUnit,
  words: dummyWords,
  stats: dummyStats,
};
