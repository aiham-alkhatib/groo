// The spaces of the program: each is a page the shell switches to.
//
// There is one, the panel itself.
//
// runsOn: 'device' -- it works on the user's own machine and subscription.
// linked: false keeps a space out of the bar.
// panel: the space IS a panel -- which one (instance.py).
// editions: which installed program shows the space.
module.exports = [
  { id: 'programmers', label: 'Programmers', runsOn: 'device', linked: true, source: 'panel', panel: 'programmers', editions: ['programmers'] },
];
