/* The shelf of faces.

   This file used to be two things. Half of it was a word list that turned a
   typed description into a glyph -- "dollar" in, `$` out -- and the other half
   was the shelf you pick from. The word list is gone.

   It went because the two ways of choosing a face settled into what they
   actually are: **emoji** is a shelf you look at, and **prompt** is a real
   drawing designed for the description. A list of keywords sat between them
   doing neither job well. It could only ever return a glyph somebody else had
   already thought of, and it kept answering a description with the nearest
   word it knew. When the search box
   over the shelf came off, nothing called it at all, and a hundred and twenty
   lines of resolver that nothing calls is not a feature, it is weight.

   What is left is the shelf itself: everything a minion might want to be, in
   one screen, in the order a person scans. */

const SHELF = `
😀 😎 🤖 👽 👑 🧙 🧑‍🍳 🧑‍⚖️ 🧑‍🏫 🧑‍💻 🧑‍🔧 🧑‍🌾 🕵️ 🦸 🧚 👻
🐝 🐢 🦊 🦉 🐬 🦅 🐺 🦁 🐘 🦋 🐙 🦈 🐧 🦜 🐞 🕊️
🌵 🌲 🌻 🍀 🌊 🔥 ⚡ ❄️ ☀️ 🌈 🌪️ 🪐 🌍 🗻 🏝️ 🌌
🍎 🍋 🍇 🍉 🥑 🥕 🍞 🧀 🍯 ☕ 🍵 🧉 🍫 🥗 🍲 🧂
⚙️ 🔧 🔨 🪛 🧰 ⛏️ 🪚 🧲 🔩 ⚗️ 🔬 🔭 🧪 💉 🩹 🧬
💻 🖥️ ⌨️ 🖱️ 💾 📀 🔌 🔋 📡 🛰️ 📶 🔗 🖨️ 📱 ☎️ 📠
📚 📖 📕 📗 📘 📙 📓 📔 📒 📑 🔖 📰 🗞️ ✏️ 🖊️ 🖌️
💼 🗂️ 📁 📂 🗄️ 📅 🗓️ 📌 📍 📎 🖇️ 📏 📐 ✂️ 🗝️ 🔐
💰 💵 💴 💶 💷 🪙 💳 🧾 🏦 📊 📈 📉 🧮 ⚖️ 🏛️ 📜
🛡️ 🗡️ ⚔️ 🏹 🎯 🧿 🔱 ⚜️ 🏆 🥇 🎖️ 🏅 👁️ 🧠 💡 🕯️
🎵 🎶 🎸 🎹 🥁 🎺 🎧 🎤 🎬 🎨 🖼️ 🎭 🧩 🎲 ♟️ 🃏
🚗 🚕 🚌 🚲 🛵 ✈️ 🚀 🛸 ⛵ 🚢 🚂 🗺️ 🧭 ⛰️ 🏠 🏢
⭐ ✨ 🌙 ☁️ 💧 🫧 🔆 🔅 ⏰ ⏳ 🧭 🔔 🔑 🚪 🪟 🧱
❤️ 🧡 💛 💚 💙 💜 🖤 🤍 🤝 ✌️ 👍 🙏 💪 🫶 🌟 ⚡
$ € £ ¥ % # @ & § ✓ ✕ ★ ☆ ♦ ▲ ●
`.trim().split(/\s+/)

/* Every glyph on the shelf, in the order it is written above. */
export function shelf() {
  return SHELF
}
