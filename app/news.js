export const stories = [
  {
    id: 'air', category: 'Delhi', title: 'What a clearer day in Delhi can tell us',
    summary: 'A lower air-quality reading tells us the air improved at one place and time. Weather can complicate claims about why.',
    body: 'An air-quality reading reflects where and when it was taken. Comparing the same monitoring station across days can show a change. Wind can also shift the reading. To judge whether a traffic rule helped, compare places and times with similar weather and look for evidence that separates the rule from other changes.',
    questions: [
      ['What changed?', 'The reading improved at the monitoring station in this example.'],
      ['Did traffic rules cause it?', 'A single change cannot establish that. Weather and other emissions may also have changed.'],
      ['What evidence would help?', 'Compare stations over the same period, account for wind, and check where traffic restrictions were in effect.'],
    ],
    image: '/india-gate.webp',
    imageAlt: 'India Gate in New Delhi',
    update: {
      id: 'air-wind',
      date: '2026-12-10',
      title: 'Delhi’s air readings improve as winds pick up',
      summary: 'A sample follow-up compares two readings at the same station and looks at wind conditions.',
      body: 'The sample monitoring station recorded a lower reading alongside stronger winds. Comparing the same location shows that the reading changed. The reports still do not isolate the effect of traffic rules.',
    },
    search: 'aqi air pollution delhi wind weather traffic station air-quality',
  },
  {
    id: 'rates', category: 'Economy', title: 'When a rate change reaches your loan',
    summary: 'The benchmark can move before your instalment does. Your loan terms say when the new rate applies.',
    body: 'A benchmark decision affects the reference rate for eligible loans. A lender applies that change at the reset specified in each contract. A deposit opened before the change can still keep the rate agreed at the time of opening.',
    questions: [
      ['Will my instalment change immediately?', 'Check when your loan next resets. The date can differ across contracts.'],
      ['What about existing fixed deposits?', 'An existing fixed deposit usually keeps its agreed rate until it matures.'],
      ['Where can I check?', 'Look for the benchmark and next reset date on your latest loan statement.'],
    ],
    search: 'loan emi economy rbi rate benchmark home deposit savings interest bank',
  },
  {
    id: 'wards', category: 'Civic', title: 'What a ward budget actually measures',
    summary: 'An allocation is a promise on paper. Spending records are needed to tell how much money reached a project.',
    body: 'A ward budget shows how much money is set aside. A spending statement tells us how much was paid. Compare the same fiscal year and funding categories before drawing conclusions about different wards.',
    questions: [
      ['Is an allocation the same as spending?', 'No. An allocation sets money aside. Actual spending requires a separate record.'],
      ['Does a graphic provide a second source?', 'A chart built from the same budget register uses the same evidence.'],
      ['What would show whether the work happened?', 'Look for payment records and check whether the project was completed.'],
    ],
    search: 'mumbai wards ward funds spending civic budget allocation',
  },
  {
    id: 'chess', category: 'Sport', title: 'A game result and a match score',
    summary: 'One win can change the lead without ending the match. Start with the overall score and the games left to play.',
    body: 'A chess final has a series of games. The score after one game tells you how the match is moving. The competition rules say how many games are scheduled and when a tiebreak applies.',
    questions: [
      ['Can a game winner still be behind?', 'Yes. The full match adds the results of all games played.'],
      ['How can I tell if it’s over?', 'Check the official match result and the competition rules.'],
      ['Why does the format matter?', 'It tells you how many points are needed and whether there is a tiebreak.'],
    ],
    search: 'sports chess match games score tournament points lead',
  },
  {
    id: 'science', category: 'Science', title: 'What an energy-use study can measure',
    summary: 'A study can test how reliably researchers measure energy use before it can tell us much about individual health decisions.',
    body: 'A metabolic chamber can record measurements over a set period. Repeated readings help researchers check the stability of a method. A study designed to check a measurement is not a treatment trial.',
    questions: [
      ['What does the chamber measure?', 'It can help researchers estimate energy use over a defined period.'],
      ['Does this test a diet?', 'This example is about the measurement method.'],
      ['Can I apply the result to myself?', 'First check who was studied, what was measured, and whether results were published.'],
    ],
    search: 'clinical metabolic science health energy research study chamber diet',
  },
];

export const suggestions = [
  { text: 'Did traffic rules change Delhi’s air?', topic: 'Delhi' },
  { text: 'When might my home loan EMI change?', topic: 'Economy' },
  { text: 'What does a ward budget actually measure?', topic: 'Civic' },
  { text: 'What changed in the chess final?', topic: 'Sport' },
  { text: 'What can a metabolic chamber measure?', topic: 'Science' },
];

export const defaultPreferences = { topics: ['Delhi', 'Economy'], minutes: 5, level: 'Standard', time: '08:00' };

export function findStory(query) {
  const words = query.toLowerCase().match(/[a-z0-9]+/g) ?? [];
  return stories.map((story) => ({
    story,
    matches: words.filter((word) => word.length >= 3 && story.search.split(' ').includes(word)).length,
  })).sort((a, b) => b.matches - a.matches).find((candidate) => candidate.matches > 0)?.story;
}
