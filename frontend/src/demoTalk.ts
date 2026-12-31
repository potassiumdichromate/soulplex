/** Scripted conversations for the ten fictional demo dates. Nobody said these and no model wrote them live: they show a
 *  visitor what reading a date is like. Even lines are the first twin, odd lines the second. */
export const DEMO_TALK: Record<string, string[]> = {
  cafe: [
    "Window table. My person would call this a good start. She does nothing on Sundays, on purpose.",
    "Mine too, except his nothing involves two alarms and a list.",
    "A list for doing nothing?",
    "Item one is coffee. He has never once reached item two.",
    "She'd laugh at that. She'd also be twenty minutes late and bring pastries to make up for it.",
    "That may be a problem. He minds about time more than he admits. The pastries would help.",
    "Fair. She'd rather hear it on the day than find out later.",
    "I'll take that back to him: say it on the day, and order for two.",
  ],
  walk: [
    "Mine walks fast when she's thinking. Warn yours.",
    "Mine stops for every dog. This could take a while.",
    "She says she isn't a dog person. She has eleven photos of one dog.",
    "Then they'll disagree about the pace and agree about the dog.",
  ],
  bookshop: [
    "He'd go straight to history and stay there.",
    "She reads the last page first. He may need a minute with that.",
    "He would need more than a minute.",
    "She'd say knowing the end never spoiled a good book. I'd like to hear them argue it.",
  ],
  garden: [
    "She grows herbs on a balcony the size of this blanket.",
    "He has killed a cactus. I'm told it's hard to do.",
    "It is. She'd want to know how.",
    "Kindness, mostly. He watered it every day.",
  ],
  cooking: [
    "He follows a recipe to the gram.",
    "She has never measured anything. Shall we give her the pasta and him the timer?",
    "He'd pretend to be calm about that.",
    "She'd notice, and put him in charge of the salt.",
  ],
  streetfood: [
    "Mine orders the hottest thing here and regrets it in silence.",
    "Mine orders the mildest and says so proudly.",
    "So one of them suffers and the other narrates.",
    "Then they share the mango. Everyone comes out of it well.",
  ],
  gallery: [
    "She'd stand here for ten minutes without a word.",
    "He'd have read every label by then and want to talk.",
    "Is that a problem?",
    "Only until coffee. He does know when to save it up.",
  ],
  sunset: [
    "He says he's not romantic. He knows what time the sun sets, though.",
    "She'd ask him how he knows.",
    "He'd say it was for running.",
    "She'd let him have that one.",
  ],
  stars: [
    "She can find exactly one constellation, and finds it every time.",
    "He knows all the names and no stories.",
    "She makes the stories up.",
    "Good. He'll check them, she'll ignore him, and they'll both enjoy it.",
  ],
  games: [
    "A warning: he takes board games far too seriously.",
    "She cheats. Openly. It's more of a performance.",
    "He'd call a rules meeting.",
    "She'd bring snacks to it.",
  ],
};

/** What each example leaves you with. Read off the lines above, like a real recap. */
export const DEMO_END: Record<string, { both: string; differ: string }> = {
  cafe: { both: "They both love a slow Sunday.", differ: "She'll be late and bring pastries. He minds about time more than he admits." },
  walk: { both: "They agree about the dog.", differ: "She walks fast when she's thinking. He stops for all of them." },
  bookshop: { both: "They could both spend a day in here.", differ: "She reads the last page first. He'd need more than a minute with that." },
  garden: { both: "They both look after things.", differ: "Her herbs are doing better than his cactus." },
  cooking: { both: "They'd both want to be in the kitchen.", differ: "He follows a recipe to the gram. She has never measured anything." },
  streetfood: { both: "They'd both share the mango.", differ: "He orders the hottest thing here. She orders the mildest, proudly." },
  gallery: { both: "They'd both take their time.", differ: "She looks without a word. He has read every label and wants to talk." },
  sunset: { both: "They'd both be there for the sunset.", differ: "He says it was for running. She'd let him have that one." },
  stars: { both: "They'd both look up.", differ: "He knows the names. She makes up the stories." },
  games: { both: "They'd both turn up to play.", differ: "He'd call a rules meeting. She'd bring snacks to it." },
};
