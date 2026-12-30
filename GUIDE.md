# The AncesTree guide

AncesTree keeps your family's tree on your own computer: everyone in it, how they're related, their photos and their life stories. It answers "how are these two related?" in English, Malay or Javanese, and shows the family as a tree, on a timeline and on a map.

This guide is for everyone in the family, on Windows or a Mac. New to AncesTree? Begin with [Start here](#start-here). Joining your family's AncesTree? [Quick start for relatives](#quick-start-for-relatives) has the five steps.

The guide is inside AncesTree too, for the version you have, without the internet: click **More** at the top right of the window, then **Guide**, or **Help** in **Settings**. Beside the harder steps in AncesTree, **How does this work?** opens the part of the guide about them.

## Contents

*Part 1: Get started*

- [Start here](#start-here)
- [Quick start for relatives](#quick-start-for-relatives)

1. [Words used in this guide](#1-words-used-in-this-guide)
2. [Install AncesTree](#2-install-ancestree): [on Windows](#on-windows), [on a Mac](#on-a-mac)
3. [The first start](#3-the-first-start)
4. [Opening and closing AncesTree](#4-opening-and-closing-ancestree)

*Part 2: Use AncesTree*

5. [A tour of the window](#5-a-tour-of-the-window)
6. [The tree](#6-the-tree)
7. [Looking at someone](#7-looking-at-someone)
8. [Adding and changing people](#8-adding-and-changing-people)
9. [Life stories](#9-life-stories)
10. [How are two people related?](#10-how-are-two-people-related)
11. [Me: telling AncesTree who you are](#11-me-telling-ancestree-who-you-are)
12. [The timeline](#12-the-timeline)
13. [The map](#13-the-map)
14. [Family facts, and what's missing](#14-family-facts-and-whats-missing)
15. [Kinship words and the dictionary](#15-kinship-words-and-the-dictionary)
16. [Copies for phones, and other files](#16-copies-for-phones-and-other-files)
17. [Bringing people in from a spreadsheet](#17-bringing-people-in-from-a-spreadsheet)

*Part 3: The family folder*: [keeping in step](#keeping-in-step), [signing in to Google](#signing-in-to-google)

18. [For relatives: join your family](#18-for-relatives-join-your-family): [if the keeper is gone](#if-the-keeper-is-gone)
19. [For the keeper: start and look after the family folder](#19-for-the-keeper-start-and-look-after-the-family-folder): [your family's Google project](#your-familys-google-project)

*Part 4: Look after AncesTree*

20. [Backups](#20-backups): [copies in another place](#copies-in-another-place), [when something is lost](#when-something-is-lost)
21. [Several families on one computer](#21-several-families-on-one-computer)
22. [Updates](#22-updates)
23. [Keep your computer safe](#23-keep-your-computer-safe)
24. [Where AncesTree keeps the family](#24-where-ancestree-keeps-the-family)
25. [When something goes wrong](#25-when-something-goes-wrong)
26. [Removing AncesTree](#26-removing-ancestree): [from this computer](#remove-ancestree-from-this-computer), [Windows' uninstaller](#windows-uninstaller)
27. [Linux](#27-linux)

---

# Part 1: Get started

## Start here

AncesTree is an app for your family's history. You install it on your computer, and the family lives there: each person, how they're related, their photos and their life stories. Nothing of your family is ever sent to AncesTree's maintainer.

Each relative who joins has the same family on their own computer. One person, **the keeper**, looks after the family's record. A relative's changes wait for the keeper, who looks at each one before it reaches everyone else. A private folder in the keeper's Google Drive, **the family folder**, carries the family between the computers:

```mermaid
flowchart LR
  K["The keeper's computer"] -->|"the keeper's changes"| F[("The family folder, in the keeper's Google Drive")]
  F -->|"the family, kept in step"| R["Each relative's computer"]
  R -->|"a relative's changes"| F
  F -->|"changes, for the keeper to look at"| K
```

- Everything in the family folder is locked on the family's computers before it goes there: Google keeps the files, but can't read them.
- Only the Google accounts the keeper invites can open the family folder, and the keeper lets in each computer.
- A family can also be kept on one computer alone, without any of this.
- Every family is its own: whoever installs AncesTree can keep their own family, through their own Google account. One computer can hold several families too, such as your mother's side and your father's, each kept apart.

*Which parts you need:*

| You are | Read |
|---|---|
| A relative, joining your family | [Quick start for relatives](#quick-start-for-relatives). Each step is in full in [Install AncesTree](#2-install-ancestree) and [Join your family](#join). Then [Part 2](#part-2-use-ancestree), as you like |
| The keeper, starting the family's AncesTree | [Install AncesTree](#2-install-ancestree), then [For the keeper](#19-for-the-keeper-start-and-look-after-the-family-folder) |
| Keeping a family on one computer, alone | [Install AncesTree](#2-install-ancestree) and [The first start](#3-the-first-start), then [Part 2](#part-2-use-ancestree) |
| Anyone, later on | [Backups](#20-backups), [Updates](#22-updates) and [When something goes wrong](#25-when-something-goes-wrong) |

*How this guide is written:*

- Words in **bold** are what you see on the screen, exactly: a button, a menu or a message.
- Each task says what it's for, who does it, and what you need before you start. Then come its steps, one action each, and what to do if it doesn't work.
- The words AncesTree uses are in [Words used in this guide](#1-words-used-in-this-guide).

## Quick start for relatives

- *What it's for:* AncesTree on your computer, with your family in it, from the download to seeing the family.
- *Who does it:* a relative whom the keeper invited.
- *Before you start:* a computer with Windows 10 or 11, or a Mac with an M1 chip or newer; the internet; the Google account your keeper invited; and your keeper's message with the invitation. Have your keeper on the phone, or able to message you, for the last step.

1. *Download AncesTree.* Open your keeper's message, and click its first link: AncesTree's latest release. Scroll down to **Assets**, and click `AncesTree_<version>_x64-setup.exe` on Windows, or `AncesTree_<version>_aarch64.dmg` on a Mac.
2. *Install it.* Open the file you downloaded. Your computer warns you about it, once: on Windows, click **More info**, then **Run anyway**; on a Mac, follow [On a Mac](#on-a-mac). The first time AncesTree starts, it fetches its database, for a minute or two.
3. *Paste the invitation.* AncesTree says **Welcome to AncesTree**: click **Join or start**. Copy your keeper's whole message. Click in the box under **Join your family's AncesTree**, press **Ctrl+V**, and click **Use this invitation**.
4. *Sign in to Google* with the account your keeper invited. Google says it hasn't verified the app: click **Advanced**, then **Go to AncesTree (unsafe)**. Tick both boxes, click **Continue**, and close the browser's tab.
5. *Ask to join.* Type a name for this computer, such as *Mak Long's laptop*, and click **Ask to join**. Read the code AncesTree shows to your keeper. Once they let your computer in, the family arrives by itself.

*If it doesn't work:* each step is in full, with pictures, in [Install AncesTree](#2-install-ancestree) and [Join your family](#join). What AncesTree's messages mean, and what to do, is in [When something goes wrong](#25-when-something-goes-wrong).

## 1. Words used in this guide

| Word | What it means |
|---|---|
| *Click* | Press the left mouse button once, or tap a laptop's touchpad once. |
| *Double-click* | Click twice, quickly. |
| *Right-click* | Press the right mouse button. On a Mac, hold **Control** and click. |
| *Drag* | Press and hold the mouse button on something, move the mouse, then let go. |
| *Point at* | Move the mouse over something, without clicking. |
| *The window* | AncesTree's own window on your screen, with the family in it. |
| *The icon by the clock* | AncesTree's small icon: a pale green square with a green leaf on it. On Windows it's at the bottom right, by the clock. On a Mac it's at the top right, in the menu bar. |
| **Ctrl** | The key marked **Ctrl** on Windows. On a Mac, use **⌘ Command** wherever this guide says **Ctrl**. |
| *The keeper* | The one person who looks after the family's record. Their computer keeps the family, and lets relatives' computers in. |
| *A relative* | Anyone else in the family with AncesTree. Their computer has the same family, kept in step with the keeper's. |
| *The family folder* | A private folder in the keeper's Google Drive, which carries the family between the family's computers. It's locked: Google keeps it, but can't read it. |
| *In step* | A computer has the family as it is in the family folder. AncesTree keeps it so by itself. |
| *The family's Google project* | The keeper's own free Google Cloud project, through which every family computer reaches the family folder. The keeper sets it up once. |
| *The client's file* | A small file from the family's Google project, which the keeper gives AncesTree. Invitations carry what's in it to relatives. |
| *The invitation* | A line of text, starting with `ATI1-`, that the keeper sends a relative so that they can join. It comes in a message with a few lines on installing AncesTree. |
| *The code* | Eight letters and numbers that a joining computer shows. The relative reads it to the keeper, who lets the computer in only if theirs shows the same. |
| *The recovery code* | The keeper's code, kept on paper. With it, the keeper can keep the family on a new computer. Without it, no one can. |
| **Contributor**, **Trusted**, **Viewer** | What a relative's computer may do, which the keeper chooses: see [What your computer may do](#what-your-computer-may-do). |
| *A backup* | A copy of the whole family, made each day by itself, to go back to if something goes wrong. |
| *A view-only copy* | The whole family in one file, for relatives on Android phones and computers without AncesTree. Nothing in it can be changed. |
| *A married-in family* | The family of someone who married into yours: their parents, brothers and sisters. |

## 2. Install AncesTree

- *What it's for:* putting AncesTree on your computer.
- *Who does it:* everyone who uses AncesTree on a computer.
- *Before you start:*
  - a Windows computer with Windows 10 or 11, or a Mac with Apple Silicon (an M1 chip or newer) and macOS 11 or newer;
  - the internet, the first time AncesTree starts. It fetches about 330 MB once;
  - to join your family: a Google account, which you tell your keeper, and the invitation your keeper sends you.

Phones and tablets can't install AncesTree. Your keeper can send you a copy to look at instead, which opens on an Android phone or tablet but not on an iPhone or iPad (see [Copies for phones](#16-copies-for-phones-and-other-files)).

To check that a download is the one AncesTree's maintainer released, see *Checking a download* in [SECURITY.md](SECURITY.md). It's for the careful, and not needed to install.

*Download AncesTree:*

1. Open the [latest release of AncesTree](https://github.com/khilfi/ancestree/releases/latest) in your web browser, or click the first link in your keeper's message.
2. Scroll down to **Assets**.
3. Click the file for your computer:

| Your computer | The file to click |
|---|---|
| Windows | `AncesTree_<version>_x64-setup.exe` |
| Mac | `AncesTree_<version>_aarch64.dmg` |

It goes to your **Downloads** folder.

*Why your computer warns you:* AncesTree is made for one family. It doesn't carry the paid signature that big companies' programs carry, so Windows and the Mac warn you about it, once, while you install it. The steps below show each warning and what to choose. After that, AncesTree updates itself, and only ever installs updates signed by its maintainer.

### On Windows

1. Open your **Downloads** folder, and double-click `AncesTree_<version>_x64-setup.exe`.
2. Windows says **Windows protected your PC**. Click **More info**.
   <!-- picture: guide/windows-1-protected.png (Windows protected your PC) -->
3. Click **Run anyway**.
   <!-- picture: guide/windows-2-run-anyway.png (the same, with Run anyway) -->
4. The installer opens. Click **Next** on each page, or **Install** where it says so, and leave what's on them as it is. It installs AncesTree for you alone, so it doesn't ask for an administrator's password.
   <!-- picture: guide/windows-3-installer.png (the installer's first page) -->
5. When it has finished installing, click **Next** once more. On the last page, keep **Run AncesTree** ticked, and click **Finish**. Tick **Create desktop shortcut** too if you'd like an icon on your desktop.
   <!-- picture: guide/windows-4-finish.png (the last page, Run AncesTree ticked) -->

AncesTree starts. Go on to [The first start](#3-the-first-start).

*If Windows says Smart App Control blocked it,* and there's no **Run anyway**, Smart App Control is switched on. It lets in only programs with the paid signature. To install AncesTree, switch it off:

1. Click **Start**, type **Smart App Control**, and open **Smart App Control settings**.
2. Choose **Off**.
   <!-- picture: guide/windows-5-smart-app-control.png (Smart App Control settings) -->
3. Open the installer again.

Switching it off is your choice. Windows may not let you switch it back on without setting up Windows again. Microsoft Defender keeps protecting your computer either way.

### On a Mac

1. Open your **Downloads** folder, and double-click `AncesTree_<version>_aarch64.dmg`.
2. In the window that opens, drag AncesTree onto the **Applications** folder.
   <!-- picture: guide/mac-1-drag-to-applications.png (the disk image's window) -->
3. Open AncesTree from your **Applications** folder. Your Mac says it couldn't check that AncesTree is safe, and doesn't open it. Click **Done**. Don't click **Move to Trash**.
   <!-- picture: guide/mac-2-not-opened.png (the Mac's message, with Done) -->
4. Open **System Settings**, then **Privacy & Security**. Scroll down to **Security**, where it says AncesTree was blocked. Click **Open Anyway**.
   <!-- picture: guide/mac-3-open-anyway.png (Privacy & Security, with Open Anyway) -->
5. Your Mac asks once more. Click **Open Anyway**, then type your Mac's password, or use Touch ID.
   <!-- picture: guide/mac-4-open-anyway-again.png (the Mac asking once more) -->

AncesTree starts, and from then on opens like any other app. Go on to [The first start](#3-the-first-start).

*If it doesn't work:* if your Mac has an Intel chip, AncesTree can't run on it: it needs an M1 chip or newer. To see which chip your Mac has, open the Apple menu, then **About This Mac**.

## 3. The first start

- *What it's for:* AncesTree's first start on a computer. It fetches the database it keeps the family in, then asks about your family.
- *Who does it:* everyone, once on each computer.
- *Before you start:* the internet, for about 330 MB, and about 1 GB free on the computer's disk.

1. AncesTree starts by itself after installing. The window says how far it has got: it fetches the database, and the Java the database runs on, and checks each before it's used. This happens only once, and takes a minute or two on a good connection.
   <!-- picture: guide/first-start.png (the window while it fetches its database) -->
2. On a new computer, AncesTree then asks about your family, in a bar at the top: **Welcome to AncesTree**. Has your family's keeper sent you an invitation? Join with it, or start your family's own. Or look around a made-up family first.
   - A relative clicks **Join or start**, then follows [Join your family](#join).
   - The keeper clicks **Join or start**, then follows [For the keeper](#19-for-the-keeper-start-and-look-after-the-family-folder).
   - To see what AncesTree can do first, click **Look around first**: it opens [the example family](#the-example-family), made up, and a family of its own. Your own is a click away.
   - To keep the family on this computer alone, click **Not now**. AncesTree works without a family folder. You can join or start one later, from **Settings → You and your family → Family folder**.

After this, AncesTree opens in a few seconds.

*If it doesn't work:* if AncesTree says **AncesTree needs the internet this once, to fetch its database**, connect to the internet: it tries again by itself. If something else is in the way, such as a full disk, it says what: put that right, and it carries on by itself.

## 4. Opening and closing AncesTree

AncesTree starts by itself when you sign in to your computer, without opening its window. It keeps your family in step in the background while it runs.

Its icon is by the clock. On Windows, it's at the bottom right; if you can't see it, click the small **^** arrow beside the clock. On a Mac, it's in the menu bar at the top right.

<!-- picture: guide/tray-menu.png (the icon's menu) -->

- *To open the window:* click the icon. Or right-click the icon and choose **Open AncesTree**. On a Mac, you can also click AncesTree in the Dock.
- *Closing the window doesn't stop AncesTree.* It keeps running by the clock, on purpose: it keeps the family in step while it runs.
- *To open AncesTree after quitting it:* on Windows, click **Start** and type *AncesTree*. On a Mac, open it from **Applications**.
- *Point at the icon* to see which family is open, and when it was last in step with its family folder.

The icon's menu (right-click the icon):

| Choice | What it does |
|---|---|
| **Open AncesTree** | Opens the window. |
| **Sync now** | Keeps the family in step with its family folder now, rather than within the minute (see [Keeping in step](#keeping-in-step)). |
| **Start when I sign in** | Ticked: AncesTree starts by itself when you sign in. Click it to untick. |
| **Check for updates** | Looks for a new version now (see [Updates](#22-updates)). |
| **Quit AncesTree** | Stops AncesTree completely, until you open it again. |

---

# Part 2: Use AncesTree

The pictures in this part show a made-up family, *Keluarga Contoh*: [the example family](#the-example-family), which you can open yourself. Your own family appears in their place.

Everyone can do what this part shows, but where it says *for the keeper*. On a relative's computer, what you change waits for the keeper, who looks at it before it reaches the rest of the family (see [Your changes](#your-changes)). On a computer let in as a **Viewer**, nothing can be changed, but you can add your own words about someone (see [What people say](#what-people-say)).

## 5. A tour of the window

![AncesTree's window, with the family tree](guide/app-window.png)

The bar along the top:

![The bar along the top, numbered](guide/app-top-bar.png)

| | Name | What it does |
|---|---|---|
| 1 | **ⓘ** | **Family facts**: facts about the whole family, and what's still missing (see [Family facts](#14-family-facts-and-whats-missing)). It's beside the family's name, however wide the window. |
| 2 | The family's name | The family you're looking at. Click it to open another family on this computer, or to add one (see [Several families on one computer](#21-several-families-on-one-computer)). In a narrow window it's shortened, as in *Keluarga…*: point at it to see it whole. |
| 3 | **In step** · 2 minutes ago | Only with a family folder: how the family stands with it. Click it to see more, or to keep in step at once (see [Keeping in step](#keeping-in-step)). |
| 4 | **Tree**, **Timeline**, **Map** | Three ways to see the family. Click one to switch. |
| 5 | **Add person** | Adds someone new (see [Adding people](#8-adding-and-changing-people)). |
| 6 | **Undo** and **Redo** | Undo takes back your last change; Redo puts it back again. Point at them to see which change. |
| 7 | **Search people…** | Finds someone by name or nickname. |
| 8 | **Me** | Tells AncesTree who you are. Once you've chosen, it shows your name, a long one shortened in a narrow window, and its menu changes or forgets it (see [Me](#11-me-telling-ancestree-who-you-are)). |
| 9 | **More** | The rest, each with its words. A number on it means something waits for you in Settings. |

In **More**:

| Name | What it does |
|---|---|
| **View-only copy…** | The whole family in one file, for phones (see [Copies](#16-copies-for-phones-and-other-files)). |
| **Picture of the tree** | The tree as it looks now, to print. |
| **Dictionary** | The words for relatives in English, Malay and Javanese. |
| **Guide** | This guide, inside AncesTree. |
| **Settings** | Settings, backups, the Trash, and the family folder. A number beside it means something waits for you there. |

In a very wide window, **More** isn't needed: **Export**, **Dictionary**, **Guide** and **Settings** sit at the right, each with its words, and **Export** holds **View-only copy…** and **Picture of the tree**. In a narrow one, **Search people…** shows its magnifying glass alone. Point at a button to see what it does.

On the tree, the timeline and the map, **Show everyone**, or **F**, shows everything again: everyone on the tree and the timeline, and every place the family is at on the map.

*With the keyboard:* press **Tab** to go from one button to the next, and **Shift+Tab** to go back. The one you're on has a blue ring around it, and shows the same few words as pointing at it does. Press **Enter** to click it. **Esc** closes what's on top, and only that: a menu or a box first, then a card on the tree, then a panel such as **Family facts** or someone's panel. In a form, it's **Cancel**. As a box or a card closes, you're back on the button that opened it.

Undo works for almost everything: adding, changing, linking and removing people. Press **Ctrl+Z** to undo and **Ctrl+Y** to redo. Undo reaches back to when AncesTree last started, through your last 100 changes. It starts afresh when everything here is replaced or put back at once: when a backup is restored, when an earlier import is taken back, and, on a relative's computer, each time a newer family arrives from the keeper. An undo is done whole or not at all: if part of it can't be put back, nothing is, it says why, and Undo starts afresh.

*Notes:* after a change, one note at the bottom right says what was done; while someone's panel is open beside the tree, the timeline or the map, at the foot of the view beside it, clear of the panel, and on the map clear of the place list too, where there's the room. On the tree, the person you've chosen and their **+** buttons move up, clear of it. Anything worth a second look is inside it, such as someone who may be in the tree already, each with its own button, and its **Undo** or **Open** stays beside it. Point at a note to keep it there.

To find someone quickly, click **Search people…** (or press **Ctrl+K**), and type part of their name or nickname. Click a name to fly to them on the tree. Typing the start of two words also works: "sit rah" finds Siti binti Rahman.

<img src="guide/app-search.png" alt="Search, with one person found" width="416">

## 6. The tree

![The tree, closer up](guide/app-tree.png)

The tree starts with the family's oldest ancestor at the centre. Each ring around them is a generation: their children on the next ring, their grandchildren on the next, and so on. Each ring says which, once, at its top. Each person is a circle with their photo, or their first letters, and their name and years underneath. While a photo is still on its way, their first letters show in its place.

It opens close enough to read the names, around the oldest ancestor: in a big family, that's the first few generations. Click **Show everyone**, or press **F**, to see everyone at once, with every ring and what it says, those of families who married in too.

*Moving around:*

| To | Do this |
|---|---|
| Move the tree | Drag an empty part of it. |
| Zoom in or out | Turn the mouse wheel, or pinch on a touchpad. Or click **−** and **+**, at the right of the tools above the tree. |
| See everyone again | Click **Show everyone**, beside them, or press **F**. |
| Open someone | Click them. Their panel opens beside the tree, and the tree moves, if it must, so they stay in view. |
| Add their parent, husband or wife, or child | Click them, then **+ Parent**, **+ Spouse** or **+ Child**, just below them (see [Adding a relative](#adding-a-relative)). |
| See more about someone | Point at them: a card shows their full name, nickname, years, age and birthplace. |
| Find your way | The small map of the whole tree, at its bottom left: click or drag in it to go there. **×** hides it, and the map button that's left in its place brings it back. It isn't shown in a small window. |

*With the keyboard:* **Tab** goes from person to person, as a page is read: a row at a time from the top, left to right. The one you're on has a blue ring around them, and shows their card. The tree moves to keep them in view. Press **Enter** to open them. **+** and **−** zoom in and out.

*The lines between people:*

- a solid line joins a child to a birth parent; a dashed line, to an adoptive or foster parent;
- a double line joins a married couple; it's dashed when they divorced;
- children hang from a small dot between their two parents: a couple's adopted and foster children too, by a dashed line. Birth parents with no marriage recorded are joined by a single pale line; an adoptive or foster parent who isn't married to the child's other parent has a line of their own.

Names sit on a soft background of their own, so a line passes behind a name, never across it. The lines from a family who married in find their way around names where they can.

*The tools above the tree:*

- **Rings** (or the name of the layout you're using) changes how the tree is laid out.
- **Filter** shows only some of the family.
- **Colour by branch** chooses what the colours mean.
- **Fold all** and **Unfold all** hide and show families who married in. To hide or show one of them, click the small **−**, or the number, such as *+12*, beside the person who married in: the number is how many are folded away.
- **Centre:** chooses which family is in the middle.
- **−**, **+** and **Show everyone**, at the right, zoom in and out, and frame the whole family, its rings and their names too.

In a narrow window, or with someone's panel open, the tools that don't fit wait under **⋯** at the end of the line.

### Layouts

<img src="guide/app-tree-layout.png" alt="The Layout menu" width="360">

| Layout | What it shows |
|---|---|
| **Rings** | The whole family, a ring per generation around the oldest ancestor. |
| **Family tree** | Top to bottom, a row per generation. |
| **Hourglass** | Someone's ancestors above them, and their descendants below. |
| **Fan chart** | Someone's ancestors in a half-circle, their father's side on the left, and their children in a row beneath. |

*The hourglass and the fan chart* are drawn from one person, and stay so while you look around:

- Click someone to open their panel. The chart stays as it is.
- To draw it from them, click **More** under their name in their panel, then **Fan from here** (or **Hourglass from here**), or double-click them.
- To step down a generation in the fan chart, double-click one of the children in the row beneath.
- **Back** and **Forward**, beside **Generations**, step through the people it was drawn from. Your mouse's own back and forward buttons do the same, over the chart.
- **−** and **+** beside **Generations** show more or fewer.

On the rings you can drag people to where you'd like them; AncesTree remembers. **Tidy up**, in the same menu, puts everyone back in their place.

*Families who married in:* when someone married into the family, their own family can be on the tree too: their parents, brothers and sisters, beside them. On the rings, choose how they're placed under **Married-in families**, in the same menu:

| Choice | What you see |
|---|---|
| **Fans** | Each family opens out from the person who married in, their parents nearest, each later generation further out. AncesTree starts with this. |
| **Discs** | Each family on whole rings of its own, apart from the others. |
| **Tucked in** | Their people on the family's own rings, at their generations. Unfolding one moves the others. |

<img src="guide/app-tree-fans-discs.png" alt="Rashid and Kamariah's family, hanging off their son Faizal, as Fans on the left and as Discs on the right" width="900">

Rashid & Kamariah's family, who hang off their son Faizal, as **Fans**, on the left, opening out from him; and as **Discs**, on the right, on a ring of its own, a line from it to him.

Whichever you choose, nobody's photo covers another's. Each computer keeps its own choice. Discs were away in 0.9.0, and are back from 0.9.1: a computer that used them before 0.9.0 shows its families as fans until you choose Discs again. Before 0.9.0 there was one more way, Settled fans: a computer that chose it shows its families as fans now, and keeps to that. Where a family who married in has rings of its own, they're in the family's generations, but don't say the number, which the main rings already say: the first of them is named for the couple in its middle, such as *Rashid & Kamariah*. The line from each of these families to the person who married in finds its way between the others, never over anyone's photo.

### Showing only some of the family

<img src="guide/app-tree-filter.png" alt="The Filter menu" width="540">

Click **Filter**, then choose:

- **Who**: **Everyone**, or **Around someone**: type a name, then choose their **Direct line**, **Ancestors**, **Descendants**, **Blood relatives** or those **Within a few links**;
- **Leave out**: families who married in, unknown parents, adoptive and foster links, people who have died, or people living;
- **Only**: some generations, people born between two years or in one place, men or women, or those missing a birth year or a photo;
- **The others**: **Hidden**, or **Faded** to keep them in view but pale.

What you choose shows as small labels under the tools. Click **×** on a label to take it away, or **Clear all**. The filter also applies to the timeline and the map.

### Families and the centre

<img src="guide/app-tree-centre.png" alt="The Centre menu, listing the families in the tree" width="929">

Click **Centre:** to see the families in the tree: the main one, its branches, and the families who married in. Point at one to light up its people on the tree. Click **Show** to bring it into view, its people with its rings and their names, or **Centre the tree here** to put it in the middle. **Use the oldest ancestor** puts the tree back as it was. "Centre" always means this: whom the tree has in its middle.

### Colours

- **Colour by branch**: each child of the oldest ancestors, and their descendants, get a colour of their own.
- **Colour by generation**: a colour per generation.
- **Colour by closeness to me**: how closely each person is related to you. This needs [Me](#11-me-telling-ancestree-who-you-are).
- **No colours**.

## 7. Looking at someone

Click someone on the tree. Their panel opens beside the tree, and the tree moves, if it must, so they're never under it. Drag the panel's edge to make it wider or narrower: it opens as wide the next time, beside the tree, the timeline and the map.

![Someone's panel, open beside the tree](guide/app-person.png)

At the top: their name, nickname, years and age, which child they are (for example "Eldest son of…"), and, once you've chosen [Me](#11-me-telling-ancestree-who-you-are), what they are to you, such as "Your father".

Under their name:

| Button | What it does |
|---|---|
| **Edit** | Change their details. |
| **Life story** | Opens their life story (see [Life stories](#9-life-stories)). |
| **More**, the three dots | The rest, in a short list: **Find relationship**, how someone else is related to them (see [How are two people related?](#10-how-are-two-people-related)); **Centre the tree here**, which puts them at the middle of the tree, and **Use the oldest ancestor** puts it back; **Same person as…**, for someone entered twice (see [Someone entered twice](#someone-entered-twice)); and **Move to Trash**, which takes them out of the tree for 30 days (see [Removing someone](#removing-someone)). In an hourglass or a fan chart, **Hourglass from here** or **Fan from here** comes first. |

The panel has three tabs:

- **Details**: everything recorded about them, such as when and where they were born, where they live, and their occupation. Below it, **Who changed this** lists the latest changes to them, and which computer they came from.
- **Relatives**: their parents, husband or wife, brothers and sisters, and children.
- **Life story**: the opening of their life story, and **Read** and **Write**, which open it large (see [Life stories](#9-life-stories)).

<img src="guide/app-person-relatives.png" alt="The Relatives tab" width="440">

To close the panel, click **×** at its top right, or press **Esc** once nothing is open over it: a menu, a box or **Family facts** opened after it closes first, and while you're finding a relationship, **Esc** ends that first. You're back on them on the tree, to go on with **Tab**. If the person goes from the tree while their panel is open, as when you **Undo** adding them, the panel closes, and if no one is left in view, the tree goes back to how it opens.

## 8. Adding and changing people

On a relative's computer, what you add and change waits for your keeper, who looks at it before it reaches the rest of the family. It shows on your computer straight away. See [Your changes](#your-changes). If your keeper let your computer in as a **Viewer**, nothing here can be changed on it.

### Adding someone new

- *What it's for:* putting someone new in the family.
- *Who does it:* anyone whose computer may change the family.

1. Click **Add person** in the top bar.
2. Type their **Full name**. It's the only thing you must fill in.
3. Fill in anything else you know (see [The details](#the-details) below).
4. Click **Add person** at the foot of the form, or press **Ctrl+Enter**.

<img src="guide/app-add-person.png" alt="The Add a person form" width="440">

They appear on the tree, not yet linked to anyone, with **+ Parent**, **+ Spouse** and **+ Child** just below them. To link them, see [Adding a relative](#adding-a-relative) and [Linking two people](#linking-two-people-already-in-the-tree).

### Changing someone's details

- *What it's for:* putting right, or adding to, what's recorded about someone.
- *Who does it:* anyone whose computer may change the family.

1. Click them on the tree.
2. Click **Edit**, under their name.
3. Change what you need.
4. Click **Save**, or press **Ctrl+Enter**. Or **Cancel**, or press **Esc**, to leave everything as it was. **Save** and **Cancel** stay at the foot of the form, however far down you are.

<img src="guide/app-person-edit.png" alt="The Edit form" width="440">

*Nothing typed is lost without a question:* if you've changed something, **Cancel** and **Esc** ask **Discard your changes?** first, and so does going to another person or view. **Keep editing**, or **Esc** again, goes back to the form as you left it; **Discard** throws the changes away. The same goes for adding someone new, for **Restart to update** in the bar at the top, and for opening another family. Closing AncesTree's window keeps the form as it is for when you open it again, but **Quit AncesTree** doesn't ask: save first.

### The details

- *Name:* their **Full name**, **Nickname** (for example *Pak Mat*), **Title** (for example *Haji* or *Dato'*), **Gender**, **Living or deceased**, and **Name in Jawi**. Leave **Living or deceased** on **From the dates** if you're not sure.
- *Now:* **Where they live now**, the place the map shows, and their **Occupation**.
- *Birth:* the **Date**, and **Where they were born**.
- *Death:* only for someone who has died. Choose **Deceased** beside their name, and it opens: the **Date**, and **Buried at**, such as *Tanah Perkuburan Islam Kg. Baru*. Where someone died isn't asked for or shown anywhere: one saved before 0.8.2 is kept, but shown nowhere, and left out of everything you send. If someone marked living has any of it filled in, it stays, with a note to choose **Deceased** or clear it. A place of death saved before 0.8.2 for someone living is asked about when you save them: it's most likely where they live.
- *Notes:* a few short notes. Write longer things in their [life story](#9-life-stories).

*Dates:* type the date as you'd say it. What AncesTree understood shows beside it, so you can see it read the day and month the right way round:

| Type | It understands |
|---|---|
| 12/3/1950, 12-3-1950 or 12.3.1950 | 12 March 1950: the day first, as in Malaysia |
| 12 March 1950, 12-Mar-1950 or 12hb Mac 1950 | 12 March 1950 |
| March 1950, Mac 1950 or 3/1950 | March 1950 |
| 1950 or tahun 1950 | 1950: a year alone is enough |
| about 1950, c. 1950, sekitar 1950, kira-kira 1950 or lebih kurang 1950 | about 1950 |
| before 1960 or sebelum 1960; after 1945 or selepas 1945 | before 1960; after 1945 |
| 1950–1955, between 1950 and 1955, or antara 1950 dan 1955 | between 1950 and 1955 |
| 1950s or tahun 1950-an | between 1950 and 1959 |

Month names work in English and Malay, in full or short: *Ogos*, *Dis*, *Sept*. If it can't read a date, it says why once you leave the box, such as "Use a 4-digit year", and the form isn't saved until it can. Empty the box to have no date. A spreadsheet's dates are read the same way (see [Bringing people in from a spreadsheet](#17-bringing-people-in-from-a-spreadsheet)).

*Or pick it from lists:* click the calendar beside the box, then choose how sure the date is (**Exact**, **About**, **Before**, **After** or **Between**), and the day, month and year. While a list is open, typing jumps to it: type "19" then "38" for 1938, or "feb" for February. The box says what you picked.

*Short years:* wherever someone's years are shown short, under them on the tree, in the **Relatives** tab, on the timeline and in search, a date that isn't certain says so: *b. c. 1920* for about 1920, *b. before 1950*, *d. after 1990*, and *b. 1976–1978* for between them, as you'd type them.

*Places:* each place is one line, with its sign: a house for where they live, a baby for where they were born. The line says what's there, such as *Kajang, Selangor · at its town*. Click it to open it; one opens at a time. To fill a place in from another, click **Same as where they live**, **Same as where they were born**, or **Same as their parents'** (or their mother's or father's, where the parents live apart).

In a place, type the **Address** in one line, as you'd write it on an envelope: *No. 12, Jalan Melati 3, 43000 Kajang*. A postcode alone will do, or just the town. As you type, AncesTree suggests where it is from the places of the country below it, which starts as Malaysia: *Kajang · Hulu Langat · Selangor · 43000 · Malaysia*. For a place in another country, change the country first. Click a suggestion to fill in the **Town**, **District**, **State** and **Postcode**. Everything stays yours to change, and an address with no suggestion is kept as you typed it.

*Where it is on the map:* nobody has to place it. AncesTree puts it there from the address, with no internet, as exactly as it knows the place, and says under **On the map** that it's **About here**, at the town or the postcode's area it found, with **Confirm** beside it. A small map shows where it went: **Looks right** confirms it. If it's wrong, drag the pin, or click the right spot, on that small map, which confirms it too. Once confirmed, it says **Confirmed** · on the map as a pin, and nothing moves it again by itself. Or paste where it is into the box beneath: numbers such as *3.0006, 101.7869*, or a link from Google Maps, Apple Maps or OpenStreetMap. The short link a phone's **Share** gives doesn't say where by itself: open it first, then copy the link the map shows, or its numbers. To take a wrong pin off, click **Forget where it is**. To put a pin before you know the address, click **Place on the map**: the town, district, state and postcode are filled in from the nearest place known, for you to keep or change.

People at one address share one pin: put it right for one of them, and it moves for everyone who lives there. If you change the address of a pin you put by hand, AncesTree asks whether to **Keep it there** or **Place it from the address**.

*Not found without the internet:* where AncesTree knows nothing of an address, or what it suggests isn't the right place, it offers to **Look it up online once**. It says first exactly what it will send, the address and its country, to Photon, a search of OpenStreetMap, which also sees your computer's internet address. Nothing else about your family goes, and nothing is ever looked up as you type. What it finds is for you to check on the small map. To have it never offered, or to stop being asked each time, see **Online address lookup** in [The map's detail](#the-maps-detail).

Suggestions come from the places on your computer, with no internet: to begin with, every town and kampung in Malaysia, Indonesia, Singapore and Brunei, and the bigger towns elsewhere; the world's postcodes once the map has fetched the world's map; and a country's every village, estate and postcode once it's downloaded. If a country's aren't on your computer yet, the form says so, with a button to download its map and places (see [The map's detail](#the-maps-detail)).

Every box in the form grows as you type, so a long name or address shows whole. **Enter** still saves, but in **Short notes**, where it starts a new line.

*Asked before saving:* if someone has an address where they were born and none where they live, AncesTree asks **Is that where they live?** first. **Move it to Where they live** moves the address and its pin there, and keeps the town where they were born. **Save as it is** saves it as you wrote it. **Keep editing**, or **Esc**, goes back to the form, saving nothing.

*No place of their own:* someone with nothing under **Where they live now** is shown where their parents live, marked *(at their parents')*: on their panel, in the map's list, and on the map beside them. It stops when you give them a place of their own. Their form says where they're shown:
- if the parents live in different places, it's the place of the parent they sit under on the tree, laid out from the oldest ancestor, whichever person the tree is centred on now. Choose **At their mother's** or **At their father's** to show them with the other instead;
- if they don't live with their parents, tick **Lives elsewhere** (or choose it), and they're shown nowhere until their place is known;
- it's never someone who has died, and never their grandparents' place: only their parents' own;
- it's only a parent by birth or adoption who's alive: never a parent who has died, a foster parent or a guardian.

### Adding a relative

- *What it's for:* adding someone's parent, husband or wife, brother or sister, or child, linked to them at once.
- *Who does it:* anyone whose computer may change the family.

1. Click the person on the tree. Just below them are **+ Parent**, **+ Spouse** and **+ Child**: click one. Or, in their panel, click the **Relatives** tab, then **+** beside **Parents**, **Married to**, **Brothers and sisters** or **Children**.
2. Choose **Someone new**, and type their name and anything else you know, the date of birth as you'd say it. Or choose **Already in the tree**, and find them by name.
3. Click **Add** (or **Link**). To add another straight after, such as the other parent or the next child, click **Add and add another**: the form empties for the next, and stays open. After a father, it offers a mother; the next child keeps the same other parent.

A whole family goes in quickly this way: add the person, then **+ Parent** for both parents, **+ Spouse**, and **+ Child** for each child, one after another.

Nothing typed is lost without a question: once you've typed something, or chosen someone already in the tree, **Cancel**, **Esc** and **×** ask **Discard your changes?** first, as the person form does. **Keep editing**, or **Esc** again, goes back to it. After **Add and add another**, the emptied form counts as nothing typed, so **Esc** then closes it at once.

A new brother or sister shares the parents already recorded. If none are recorded, an "unknown parent" joins them for now, shown as **?** on the tree. Click the **?** later to fill them in. An unknown parent goes to the Trash with the last of their children, and comes back with whichever of them comes back first.

### Linking two people already in the tree

- *What it's for:* saying how two people already in the tree are related.
- *Who does it:* anyone whose computer may change the family.

1. Point at the first person on the tree. A small blue arrow appears at their edge.
2. Drag the arrow onto the second person.
3. Choose what the first person is to the second: for example **Father**, **Daughter**, **Wife** or **Brother**. **More…** shows other kinds, such as an adoptive father.

To link nobody after all, press **Esc**, or click the × at the card's corner.

To change or remove a link, click the line between the two people, or use the **…** button beside a relative in the **Relatives** tab. There you can change the kind of link (for example to adoptive), change a marriage to **Divorced** or **Widowed**, or click **Remove link** (**Remove**, on the line). Removing a link keeps both people. Two parents of the same children who aren't recorded as married have a line between them too: click it, then **Record them as married**, if they were.

### Birth order

AncesTree works out who's eldest from their dates of birth. When it can't be sure, the **Relatives** tab says so: drag the children into order, eldest first, by the handle beside each name.

A date that's only *about*, *before* or *between* decides only where it can't overlap the other: *about 1945* against *1942* could be either way round. Until an order is set, the words that depend on it say both, such as *pakdhé / paklik* in Basa Jawa, and *mak cik* rather than *mak su*.

An order you set stays when a child is added later. The new child takes their place by their date of birth, or comes last if they have none, until you drag them into place.

### Photos

- *What it's for:* a photo of someone, in their circle on the tree and in their panel.
- *Who does it:* anyone whose computer may change the family.
- *Before you start:* the photo on your computer: JPEG, PNG, WebP, HEIC, GIF, BMP or TIFF, up to 20 MB.

1. Click the person on the tree.
2. Click the circle at the top of their panel.
3. Click **Choose a photo…**, and choose a photo from your computer.
4. Drag the photo and use **Zoom** to fit their face in the circle.
5. Click **Save photo**.

To crop it again later, click the circle and **Adjust crop**. **Remove** takes the photo off, but the photo itself stays in the person's folder, as an earlier one does when you choose another: in the family's backups, and on its other computers. AncesTree keeps a photo without what the camera wrote into it, such as where it was taken, so that never travels with the family.

*If it doesn't work:* a photo over 20 MB won't go in. Make a smaller copy of it, and choose that.

### Removing someone

- *What it's for:* taking someone out of the tree, with their links.
- *Who does it:* anyone whose computer may change the family.

1. Click them on the tree, then **More** under their name, then **Move to Trash**.
2. Click **Move to Trash** again to confirm.

Everything can be brought back, photo included, for 30 days: click **Undo** at once, or open **Settings → Trash** and click **Restore** beside them. Someone brought back another way, as by a relative's change, stays listed there without **Restore**, marked "In the tree again". After 30 days they go from the Trash for good. What was made before still has them: backups, until they run out, and any copy or file you've given someone.

Their links come back with them, checked as a new link is. One that the tree's rules now refuse stays out, and AncesTree says which and why: say, if they'd become their own ancestor, or a child they're a birth parent of has been given two other birth parents since.

![The Trash, with one person in it](guide/app-settings-trash.png)

### Kinds of parent link

- *What it's for:* the kinds of parent a child can have besides birth: adoptive, foster, or one you add, such as guardian.
- *Who does it:* the keeper.

Only birth links count as blood, for the tree's lineage and the relationship finder.

1. Open **Settings → Kinship → Relationship kinds**.
2. Click **Add kind**, and type its name, then what the parent and the child are called, in English and, if you like, Malay and Javanese.
3. Choose whether such children sit under that parent in the tree: **Place these children under this parent in the tree**.
4. Click **Add kind** at the foot of the window.

In the list, **In the tree** changes that later, and **Offered**, turned off, hides a kind when linking: the links that use it stay.

Once you've typed something in a kind, **Cancel**, **Esc** and **×** ask **Discard your changes?** first.

![Relationship kinds in Settings](guide/app-settings-kinds.png)

### Someone entered twice

- *What it's for:* making one person of someone who's in the tree twice: added by two relatives, added again by an import, or added after AncesTree said **There's already a … in the tree**.
- *Who does it:* anyone whose computer may change the family.

1. Click the one you want to keep, then **More**, then **Same person as…**.
2. Type the other one's name, and choose them.
3. Check what will happen: the details and links that move across, and the photo and life story.
4. Click **Make them one person**.

The one you kept takes the other's details, photo and life story where they have none, and all of their links, each marriage in its place among theirs. The other goes to the Trash. **Undo** puts them back as two, photos and stories too.

A link that can't move stays with the other, and the check says why: a birth father, say, where the one you kept has one already. Their birth mother still moves across.

AncesTree offers it where someone may be in the tree twice, with the two already chosen:

- when you add someone and it says **There's already a … in the tree**, click **Same person as…** on that message;
- in **Family facts**, on its **What's missing** tab, under **Possibly entered twice**: people with the same name, and birth years close together or not known.

*If it doesn't work:* if **Undo** says the photo or story has changed since, it leaves them as they are: someone has changed the one you kept since. Move the copied photo or story by hand, or restore a backup.

## 9. Life stories

- *What it's for:* someone's life story: their story itself, the parts of their life, with pictures, sayings and sources, and a page to read it all.
- *Who does it:* anyone whose computer may change the family writes. Everyone can read, in a view-only copy too.

1. Click the person on the tree, then **Life story** under their name, beside **Edit**. Or click the small book mark on their photo, on the tree, the timeline or the map: it shows on anyone who has a story.
2. The life story opens large, in the middle of the screen. Someone with a story opens on **Read**; someone without, on **Write**. Switch between them at the top. **Esc** closes it.
3. In **Write**, write their story. It saves itself as you type; it says **Saved** when it has.

![Writing a life story: sayings, a message and life values among the parts of their life](guide/app-life-story-write.png)

*Writing:*
- The buttons above the story make text bold or italic, add headings, lists and links.
- **Add a picture** puts a photo inside the story, with a caption. You can also drag a picture into the story. AncesTree keeps a smaller copy of it, at most 1,600 pixels each way: keep the original of a certificate or letter somewhere safe yourself.
- Under the story, **The parts of their life**: notable accomplishments; early life, middle life and later life; character and mannerisms; sayings and quotes; a message to the next generations; life values kept for life; hobbies; hidden talents, the useless ones too; and free notes. Click one to open it. Fill in only those you want: an empty one doesn't show when it's read.
- A list, such as **Hobbies**, takes one a line: **Enter** starts the next. **Add a saying** takes what they used to say, with when or to whom, if known. Early, middle and later life can each have a picture.
- Last, **Sources** lists where it came from: "Birth certificate, 1938", or "A talk with Nenek". Click **Add a source** for each.

*Reading:* **Read** lays it all out as a page of its own: their photo, name and dates at the top, with the line of their life beside it, a sentence for each: *Born 12 March 1950 in Kuantan, Pahang*, *Married …*, *Aminah binti Hassan, a daughter, born 1962*, *Died …*; where they live, or *Lived in* for someone who has died; their story; each part as a card, the sayings as large quotes and the message to the next generations framed; their family, each a click away; and the sources. **Print** prints the page alone, on A4; to keep it as a PDF, choose to save as a PDF in the print window.

![A life story to read: the photo, name and the line of their life, their story, and the parts as cards](guide/app-life-story.png)

The **Life story** tab in their panel shows the story's opening and which parts are written, with **Read** and **Write**.

<img src="guide/app-person-story.png" alt="The Life story tab: the story's opening, the parts written, and Read and Write" width="440">

### What people say

- *What it's for:* your own words about someone: what you remember of them, how they were, what they meant to you.
- *Who does it:* anyone in the family, on any computer of the family, a viewer's too. Everyone can read them.

1. Open their life story, and click **Add your words** under **What people say about** them, near the bottom of the page.
2. Write what you remember, and click **Save**. Closing the story before that asks **Discard your changes?** first.

They're signed with your name under **Me** (see [Me](#11-me-telling-ancestree-who-you-are)), or, if you haven't chosen yourself there, your computer's name in the family folder, or *Written on this computer*, and today's date. Words written on another computer show its name beside the writer's, such as *Nor binti Hassan (Nor's laptop)*, so you can always tell where they came from.

![What people say about Hassan bin Ismail: two people's words, and new words being written](guide/app-life-story-said.png)

- **Change** and **Take back** show beside your own words, on the computer you wrote them on. No one else can change them.
- The family's keeper can **Take out** anyone's words.
- On a relative's computer, your words go to the keeper first, as other changes do. A trusted computer's come in by themselves, and so does taking your own words back. From a viewer's computer, your words are all that goes, and they always wait for the keeper.
- They show in a view-only copy, and on the printed page.

*Where it's kept:* everything is in one file, `biography.md` in the person's folder: the story, then each part under its own heading (such as `## Early life`), then what people say under `## What people say`, each a quote with who wrote it and when, then the sources. Notepad and Obsidian open it as before. If it's changed there while you're writing it in AncesTree too, AncesTree asks which to keep: **Keep my version**, or **Use the file's version**. A story written before shows as their story, as it was. Only the words after the last `## What people say` are anyone's: one written into the story itself becomes `### What people say` when it's saved.

## 10. How are two people related?

- *What it's for:* what one person is to another, in English, Malay or Javanese, with the path between them on the tree.
- *Who does it:* everyone.

1. Click the first person on the tree, then **More** under their name, then **Find relationship**.
2. A yellow bar asks you to click anyone. Click the second person on the tree. Or press **Ctrl+K** and search for them.

<img src="guide/app-find-start.png" alt="The bar asking you to click the second person" width="636">

The answer appears in the panel, and the path between them lights up on the tree.

![The answer, with the path lit up on the tree](guide/app-find-result.png)

- **English**, **Melayu** and **Jawa** switch the language of the answer.
- **What does this mean?** explains it, for example by their shared grandparents.
- **The other way round** gives the answer from the second person's side.
- **Also related as…** shows other ways they're related, if there are any. Two ways that say it equally well are both shown, the same whichever of the two you start from. One said the same way twice, as for a great-grandson by both his parents, says the other way round under it.
- A husband's other wife is a *co-wife* (*madu*) only where both were married to him at the same time. One who died before he married again is *her husband's other wife*, or *her late husband's other wife* once he has died.
- **Swap** swaps the two people. **Pick another person** compares the first person with someone else. **Done** finishes.

## 11. Me: telling AncesTree who you are

- *What it's for:* telling AncesTree which person in the family you are. Every panel then says what each person is to you, like "your pak long", and the tree can colour everyone by how close they are to you.
- *Who does it:* everyone, on their own computer.

1. Click **Me** in the top bar.
2. Type your name, and click yourself in the list.

<img src="guide/app-me.png" alt="Choosing which person you are" width="480">

Once you've chosen, the **Me** button shows your name. Click it for these choices:

<img src="guide/app-me-menu.png" alt="The Me menu" width="276">

- **Open my panel**;
- **How is someone related to me?**;
- **Colour by closeness to me**;
- **I'm someone else…**, to choose again;
- **Forget who I am**, so nothing says "your" until you choose again.

Each computer keeps its own choice, in the **Me** menu alone. If the person you chose goes to the Trash, **Me** says so, with **I'm someone else…** and **Forget who I am**.

## 12. The timeline

Click **Timeline** in the top bar. Everyone appears along the years, with a bar across their life.

![The timeline](guide/app-timeline.png)

- Each person is named as on the tree, with their nickname after: *Hassan bin Ismail “Acan”*.
- The colours are the tree's (see [Colours](#colours)), and the key above the years says what each means: a branch by whom it starts with, *Acan's branch*, or a generation. Grey is for those with no colour of their own: by branch, the oldest generations and the families who married in.
- **Group by** puts people in rows by **Generation** or **Branch**. **Sort by** orders them.
- Turn the mouse wheel to move down the list. Hold **Ctrl** and turn the wheel to zoom in and out on the years, or pinch on a touchpad or a touch screen. Drag to move along the years; **Shift** and the wheel, or a sideways swipe, move along them too.
- **Show everyone**, or **F**, shows all the years and everyone again.
- A bar ending in an arrow is someone living. A bar that fades out is someone whose death isn't recorded.
- People with no birth year wait at the bottom, under **Undated**. Add their year of birth to place them.

## 13. The map

Click **Map** in the top bar. It shows where the family lives, or where they were born. It opens showing every place they're at, wherever in the world; **F**, or the last of the buttons in its corner, shows them all again.

![The map](guide/app-map.png)

- **Show** chooses **Where they live** or **Where they were born**.
- **Moves** draws a line from where each person was born to where they live.
- No name covers another, or a circle or a photo. Where there's no room under a circle, its name goes above it or beside it; where there's none at all, point at the circle to read it.
- Turn the mouse wheel to zoom. A country's or a state's circle shows how many people are there: click it to zoom in to them, close enough that it parts into its states or towns. Where a country's states would crowd each other, the country is one circle until you zoom in. Close up, you see each person's photo in their town; until a photo has come, their initials show. Someone whose place isn't confirmed, found at their house, street, postcode's area or town, is a round photo with a soft ring around them, which says *about here*. Someone whose place is confirmed, placed by hand or with **Looks right**, is a pin like Google Maps', its point exactly on the spot, their photo or initials in its head.

![A confirmed home as a pin, and a town's people about there](guide/app-map-pins.png)

- *People at one confirmed spot*, within about 2 metres of each other, the same house to anyone looking, are one pin: the eldest's photo, with how many are there, named by the eldest of them, *Fatimah and 2 more*. Point at it for the address. Click it, and they stand in columns above it, up to 8 to a column, each a click from their panel, with the address at the top; more than 40 open as a list. Someone alone at their spot opens with one click. Someone a few metres away, such as a child next door, keeps a pin of their own: zoom in, the map goes as far as about 15 centimetres to a dot, to tell them apart.
- *Too close together to show apart*, people become one circle, named by the eldest of them: *Fatimah and 2 more*. Point at it to see the first few names and where they are. Where zooming in wouldn't part them, or the map is zoomed in as far as it goes, a click opens it where it is: their photos around the spot, each with a line to where they really are and their name under it. Click a photo to open their panel; press **Esc**, or click anywhere else, to fold it back. Where zooming in would part them, a click zooms in, and **Open here**, under the circle as you point at it, opens it without zooming. More than 12 open as a list, each with their place, and **Show them on the tree** shows just them there (the chip *Only these 40 people* brings everyone back). With the keyboard: **Tab** to a circle or a pin, **Enter** to open it, the arrow keys to move between its people. A view-only copy does the same.

![A circle opened where it is: six people around their spot, each with a line to where they live](guide/app-map-bundle.png)

- Zoom in for more. Once the map's detail is on your computer (below), the map shows the land as OpenStreetMap draws it: towns, kampungs, roads, rivers and districts, each in its own name, with the English beneath where it differs. Without it, and in a view-only copy, the map draws each district and names the towns around your family's places as you zoom in.
- The list on the right counts people by country, state and town, each town with its district: *Kampung Laut, Tumpat* under *Kelantan*. A country without states, such as Singapore or Brunei, lists its towns. Someone with no place of their own is with their parents, marked *(at their mother's)* or whoever's it is. Click a name to see them on the map. The button saying how many are placed, *64 placed*, opens and closes the list. On a narrow window, it steps aside when someone's panel opens and comes back as the panel closes; opened meanwhile, it lies over the map.
- **Not on the map yet** lists those with no place recorded. Click **Add where they live** to fill it in there and then.

The map's towns and borders come with AncesTree, so it needs no internet for them. It knows every town and kampung in Malaysia, Indonesia, Singapore and Brunei, by its other spellings too, and towns of 1,000 people or more elsewhere. A country downloaded in **Settings → Map** brings its every town and village too (below). A person's **Lives in** says their district too, where the map knows their town. The map's corner names who made it, OpenStreetMap's contributors first, and **Settings → About** says who made each part, under what licence.

### A town the map doesn't know

- *What it's for:* putting a town on the map by hand, when the map doesn't know it.
- *Who does it:* the keeper.

A town the map doesn't know is placed at the middle of its state or country, under **Placed roughly**. If it's in a country you haven't downloaded, download that country first (see [The map's detail](#the-maps-detail)): the map then knows its every village, estate and postcode.

1. Click **Put it on the map** beside it.
2. Click the right spot on the map.

It's then listed under **Put on the map by hand**, at the foot of the list: click the × beside it there to take it off again.

### The map's detail

- *What it's for:* any country close up, as OpenStreetMap draws it, and its every town, village and postcode, kept on your computer.
- *Who does it:* everyone, on their own computer.
- *Before you start:* the internet. The world's map, with its towns and postcodes, is about 67 MB; a country is from under 1 MB to 1.4 GB: Malaysia about 158 MB, Indonesia about 709 MB. Four are far bigger, and come in parts: the United States 8.2 GB, Canada 7.3 GB, Russia 7.2 GB and China 3 GB for the whole of each.

The first time you open the map, AncesTree fetches the world's map from OpenStreetMap by itself, once, with the world's towns of 500 people or more and its postcodes. For a country close up:

1. Open **Settings → Map**. The countries where your family lives or was born come first, under **Where your family lives or was born**; every other below.
2. Find the country. To find it quickly, type its name in **Find a country or a state**.
3. Click **Download** beside it.

A country brings its map and its places: every town, village and kampung, and the places people say they lived or were born at, such as estates, camps and hospitals, with its postcodes, so each is found on the map.

The biggest countries come in parts, one for each state or province: the United States, Canada, China and Russia. **Download** beside the country brings all of it; one state alone is 1.4 GB at most. To fetch only one state, open the list of its states beneath it, and click **Download** beside that one: the country's places come with it.

Each part is checked before it's used, and kept on your computer, so the map looks nothing up online as you use it. **Remove** takes a country off again, its places with it.

When a country's places come, AncesTree looks again at everyone there whose pin was placed only by their town or postcode area, and moves each to a better spot where it now knows one. Nothing you placed by hand moves. **Settings → Map** says how many moved. It isn't one of your changes, so **Undo** and **Redo** stay as they were: they still take back, and put back, what you did. On a relative's computer this is left to the keeper's, so it doesn't send them changes to look at: the better pins arrive from the keeper.

*Online address lookup:* where an address isn't found without the internet, a person's form offers to **Look it up online once** (see [The details](#the-details)). In **Settings → Map**, **Online address lookup** says whether it asks you first each time (**Ask each time**), goes ahead **Without asking**, or is **Never** offered. It's for this computer alone.

*Online detail where the packs end:* beyond what you've downloaded, such as a town in another country close up, or Germany closer than its map goes, the map is drawn more coarsely. To see those places in detail too, turn on **Online detail where the packs end** in **Settings → Map**. AncesTree then asks OpenFreeMap, a free map service, for those parts of the map as you look at them, so OpenFreeMap learns which parts of the world you look at, from your computer's internet address. It's told nothing about your family, and nothing where a pack has the detail. It's off unless you turn it on; turned off, the map asks nothing of the internet. Without the internet, the map carries on from the packs.

## 14. Family facts, and what's missing

**Family facts** shows facts about the whole family: how many people and generations, the oldest and youngest, the longest life, the biggest family, the most common names, birthdays and remembrance days this month, and what's still to fill in. Click the **ⓘ** beside the family's name, at the top left. It opens on the left, below the tools of the tree, the timeline or the map, so they stay in reach. Click a name to open their panel. Click the **ⓘ** again, or **×**, to close it. **Esc** closes it too, once anything opened over it has closed.

Its charts, of the generations and of births by decade, have a bar for each. Where there isn't room to name every bar, only some are named, every other one or every third, the latest always among them: the bars between are still there, and pointing at one says what it is.

![Family facts](guide/app-family-facts.png)

**What's missing**, its second tab, lists what the family's record doesn't say yet, with a quick way to fill in each: genders, dates of birth, birth order, unknown parents, photos, where people live, grown-ups shown at their parents' for want of a place of their own, people with an address whose place on the map isn't confirmed (**Not confirmed on the map**: click **Confirm** where it's right, or **Place it**, and drag it on the small map; or, where the address was saved under where they were born, **Move it to Where they live**), people not linked to anyone, and people possibly entered twice (see [Someone entered twice](#someone-entered-twice)). Click **What's missing** at the top of **Family facts**, or **Fill them in…** under *Still to fill in*. Every fix can be undone. It's in AncesTree itself, not in a view-only copy.

At the top, rarely, **A loop of parents**: someone recorded as their own ancestor, "Ismail is Hassan's parent, Hassan is Ali's, and Ali is Ismail's". AncesTree refuses a link like that, but a family could store one before 0.8.7. The tree is drawn without the newest of its links, the likeliest mistake: click **Take out …** to take that one out, or open them and put it right. Undo can't put a link back that makes the loop again.

Beside it, as rarely, **A child with three birth parents**: "Ali has three birth parents: Hassan, Siti and Yusof", which a family could store before 0.8.7 too. The newest link is the likeliest mistake: click **Take out …** to take it out, or open them and change its kind, to adoptive, say. Until it's put right, a relative's computer can't take the family in, so it's worth doing at once. Undo can't put it back.

![What's missing, in Family facts](guide/app-family-facts-missing.png)

## 15. Kinship words and the dictionary

AncesTree knows the words for relatives in three languages: English, Bahasa Melayu and Basa Jawa.

### Choosing the words

- *What it's for:* the language AncesTree's words for relatives are in, and the titles your family uses for uncles and aunts.
- *Who does it:* everyone, for their own computer. In a family folder, the keeper sets the titles for everyone.

The language is chosen where the words are: click **English**, **Melayu** or **Jawa** beside the answer of [How are two people related?](#10-how-are-two-people-related), or at the top of the **Dictionary**. The answers, the **Relatives** tab and the dictionary all follow it. The rest of AncesTree stays in English.

The titles:

1. Open **Settings → Kinship**.
2. Under **Malay birth-order titles**, check the titles for uncles and aunts by birth order, such as *Long*, *Ngah* and *Lang*, and *Su* for the youngest. Change them if your family says them differently, then click **Save titles**. On a relative's computer, the keeper's titles are shown, not changed.

![The Malay birth-order titles in Settings](guide/app-settings-kinship.png)

### The dictionary

**Dictionary**, in the top bar's **More**, lists every word AncesTree uses for a relative in the three languages, with other words people say. Type in **Search words or relations…** to find one.

![The kinship dictionary](guide/app-dictionary.png)

## 16. Copies for phones, and other files

Click **More** in the top bar: its first two are what AncesTree makes for others. In a very wide window, they're under **Export**, in the bar itself.

<img src="guide/app-export.png" alt="More's menu, with View-only copy… and Picture of the tree first" width="242">

| Choice | What you get |
|---|---|
| **View-only copy…** | The whole family in one file, to give to relatives without AncesTree. It opens in the web browser of a computer, or of an Android phone or tablet, and nothing in it can be changed. iPhones and iPads can't open it. |
| **Picture of the tree** | The tree as it looks now, to print: point at it, then click **PNG**, a picture, or **SVG**, which stays sharp at any size: choose it for a big tree, whose names a PNG makes too small to read. Away from the tree, it offers **Open the tree** first. |

Each goes to your **Downloads** folder, and AncesTree says so, with its name: click **Show in folder** to see it there.

To move the family to another computer, use a backup: see [Moving the family to another computer](#moving-the-family-to-another-computer).

### A copy for phones

- *What it's for:* the whole family in one file, for relatives on Android phones and tablets, or on computers without AncesTree.
- *Who does it:* everyone.

1. Click **More**, then **View-only copy…**. In a very wide window, click **Export**, then **View-only copy…**.
2. Give it a **Title**, such as the family's name.
3. For copies that go beyond close family, choose **Hide their details** under **Living people**. Living people's day and month of birth, places, notes and life stories are then left out. Everyone else's places show to their town: no one's house address, postcode or exact pin, as someone living may live where a relative who has died lived.
4. If you like, tick **Lock the copy with a password**, and type one of 10 characters or more. Tell them the password by phone, not with the file.
5. Click **Make the copy**.

<img src="guide/app-view-only-copy.png" alt="Making a view-only copy" width="544">

Send the file by WhatsApp, email or a USB stick. A copy is the family as it is today. It never changes; to update someone, send them a new copy.

To send you a correction, or people to add, a relative with a copy clicks **More** in it, then **Import template**, fills it in with Excel and sends it to you. You bring it in as in [Bringing people in from a spreadsheet](#17-bringing-people-in-from-a-spreadsheet).

*If it doesn't work:* on an Android phone, open the file with Chrome. iPhones and iPads can't open it: they show the file without running it. Someone with one can open it on a computer, or you can send them a **Picture of the tree** instead.

## 17. Bringing people in from a spreadsheet

- *What it's for:* people from an Excel spreadsheet: a branch a cousin typed up, or corrections.
- *Who does it:* the keeper. A relative can fill in the template and send it to the keeper: **Settings → Import** on their computer has the template, and doesn't bring a file in.
- *Before you start:* Excel, or another program that saves CSV files.

1. Open **Settings → Import**.
2. Click **Template (.csv)** to get an empty spreadsheet with the right columns. **Example (.csv)** is the same, filled in with the example family, every column used, to show what a spreadsheet can hold. Each goes to your **Downloads** folder, and AncesTree says so: click **Show in folder** to find it.
3. Fill it in with Excel, one row per person. Only **Full name** is needed. Save it as **CSV UTF-8**.
4. Click **Choose a file…**, and choose it.
5. AncesTree shows every change it would make, each with a tick. Untick what you don't want, and answer any questions under **To check**.
6. Click **Import … changes**.

![Importing from a spreadsheet](guide/app-settings-import.png)

AncesTree makes a backup first. **Undo** takes the whole import back. Later, **Take back…** under **Earlier imports** does the same: the people it added go to the Trash, and **Undo** and **Redo** start afresh.

*If it doesn't work:* if AncesTree says the file is an Excel workbook, open it in Excel and save it again as **CSV UTF-8**, then choose the new file.

*Before you save it:* a CSV holds one sheet, the one that's open, so save each branch's sheet as a file of its own. In merged cells, only the first row keeps what they say: write the parents in each child's row. Choose **CSV UTF-8**, not plain **CSV**, which turns Jawi, Chinese and Tamil into question marks. Leave a cell empty where you don't know.

*Addresses:* the template has **Address**, **Postcode** and **District** columns, after **Lives in**: the district for a place with no postcode. AncesTree puts everyone it brings in with an address on the map, with no internet, as part of the import, and says before you import how many it found at their postcode's area, how many at their town, and how many it couldn't place. For someone already in the tree, an address written differently is shown as a change, unticked, for you to tick if it's right.

*Dates and places:* dates are read as they're typed, the day first: *12/3/1950*, *12-Mar-1950*, *3/1950*, *c. 1950*, *before 1900*, *1910-1915*, or a decade, *1950s*. A place is *Town, state*, with the country last when it isn't Malaysia, and each part is read for what the map knows it as. A state written alone is the state; *Melaka*, *Kuala Lumpur*, *Putrajaya* and *Labuan* alone are also the town of that name. Then: in *Taman Melati, Gombak*, Gombak is a place in Malaysia, not a country; a town of Singapore, Brunei or Thailand written alone, such as *Pattani*, is in its country. A postcode Excel has taken the leading zero from, *1000* for *01000*, isn't a change. A date whose day and month Excel may have turned round is shown unticked, saying so.

*Where on the map:* **Location** is where they live as a phone's map gives it, such as `2.9927, 101.7909`. In Google Maps, press and hold the spot, then copy the numbers it shows. A location puts them on the map exactly there, as a pin, as if you'd placed it by hand.

*What a spreadsheet can't hold:* their photos, life stories and sources; who **Me** is; which of two marriages came first; a birth order set by hand; and towns you've put on the map by hand. Add those in AncesTree itself.

---

# Part 3: The family folder

The family folder keeps every family computer in step, through a private folder in the keeper's Google Drive:

- the keeper's changes reach every relative's computer by themselves, photos and stories too;
- a relative's changes go to the keeper, who looks at each before it reaches everyone else;
- everything in Google Drive is locked on the family's computers first. Google keeps the files, but can't read them.

AncesTree reaches Google Drive through *the family's Google project*: the keeper's own, set up once (see [Your family's Google project](#your-familys-google-project)). Nothing of one family goes through another's project, or through AncesTree's maintainer.

AncesTree must be running for the family to keep in step. It runs by the clock, so leave it there. A family kept on one computer alone needs none of this part.

The pictures in this part show the made-up family too: its Google accounts, computer names, codes and invitation are all made up. Yours appear in their place.

### Keeping in step

At the top of the window, beside the family's name, AncesTree says how the family stands with its family folder:

| It says | What it means |
|---|---|
| **In step** · 2 minutes ago | All's well: the family is in step with everyone's. |
| **Keeping in step…** | AncesTree is keeping in step just now. |
| **Offline** · in step 3 hours ago | There's no internet, or this Wi-Fi wants something first, on a page of its own. AncesTree tries again every minute. |
| **Not in step since** Tue 1 Oct | Nothing has gone through for over a day. Click it to see why. |
| **Waiting to be let in** | Your keeper hasn't let this computer in yet. The code to read to them is in **Settings → You and your family → Family folder**. |
| **On its way here** | You've been let in, and the family is arriving for the first time. It can be changed here once it has. Or, on the keeper's new computer, it's coming back from the family folder: change nothing until it has arrived, as it takes the place of what's here. |
| **Removed from the family** | Your keeper took this computer out: nothing new reaches it (see [Leaving the family](#leaving-the-family)). |
| **Sign in to Google** | The sign-in has ended. Open **Settings → You and your family → Family folder**, and sign in again. |
| **Moving the family folder** | You're moving it to another Google account or project: finish in **Settings → You and your family → Family folder**, with **Rebuild it here**. |
| **Family folder gone**, **Family folder to rebuild**, **Needs its Google project**, **Not keeping in step**, or **Not in step** | Something's in the way. Click it to see what. |

In a smaller window, only its sign shows: a tick when all's well, a clock while it waits, a warning when something's in the way. Point at it, or click it, to read it.

Click it to see when the family was last in step; when it last arrived, on a relative's computer, or when your last change went out, on the keeper's; and what waits. **Sync now** keeps in step at once.

<img src="guide/app-in-step.png" alt="The family's name at the top, In step beside it, and its window open" width="640">

The icon by the clock says the same when you point at it, and its menu has **Sync now** too.

AncesTree keeps in step every minute while it runs, a few seconds after each change you make, when you come back to its window, and once more before it closes.

### Signing in to Google

- *What it's for:* letting AncesTree reach the family folder in Google Drive.
- *Who does it:* everyone in a family folder, once on each computer: relatives with the account the keeper invited, and the keeper with the account that holds the family folder.
- *Before you start:* the Google account, and its password.

1. Open **Settings → You and your family → Family folder**, and click **Sign in with Google**. Google's page opens in your web browser.

   ![Settings → You and your family → Family folder, before signing in](guide/app-settings-family-folder.png)

2. Choose your Google account. A relative chooses the account their keeper invited.
3. Google says **Google hasn't verified this app**. The family's Google project is the keeper's own, and Google hasn't checked it, as it's for one family. Click **Advanced**, then **Go to AncesTree (unsafe)**. If your keeper gave their project another name, it shows that name instead.
   <!-- picture: guide/google-1-not-verified.png (Google hasn't verified this app) -->
   <!-- picture: guide/google-2-advanced.png (the same after Advanced, with Go to AncesTree (unsafe)) -->
4. Google asks what AncesTree may do. Tick both boxes, then click **Continue**:
   - seeing your Google Drive's files, so that AncesTree can find the family folder;
   - changing only the files AncesTree itself makes.

   AncesTree only ever looks in the family's folder, and in a small folder it makes for what a relative sends the keeper.
   <!-- picture: guide/google-3-access.png (what AncesTree may do, both boxes ticked) -->
5. The page says **Done. You can close this tab and go back to AncesTree.** Close the tab, and go back to AncesTree.
   <!-- picture: guide/google-4-done.png (Done. You can close this tab) -->

*If it doesn't work:*

- **Both boxes need ticking on Google's page**: sign in again, and tick both boxes.
- AncesTree says **That was …**, and that this computer's family folder is with another account: you signed in with another Google account. Sign in again, and on Google's page choose the account it names. If your browser keeps choosing the other one, see [When something goes wrong](#25-when-something-goes-wrong).

## 18. For relatives: join your family

```mermaid
sequenceDiagram
  participant R as You, the relative
  participant K as Your keeper
  K->>R: The invitation, by message or email
  R->>R: Paste it, sign in to Google, name your computer, Ask to join
  R-->>K: The request goes through the family folder
  Note over K: It reaches the keeper's computer within a minute or two
  R->>K: The code on your screen, read out by phone or message
  K->>K: The same code? Let in, as Contributor, Trusted or Viewer
  K-->>R: The family arrives on your computer, photos and stories too
```

### Join

- *What it's for:* joining your family's AncesTree: the family arrives on your computer, and keeps in step.
- *Who does it:* a relative the keeper invited, or the keeper on another computer of their own (see [Your own other computers](#your-own-other-computers)).
- *Before you start:*
  - AncesTree installed (see [Install AncesTree](#2-install-ancestree));
  - your keeper's message with the invitation: a line of text that starts with `ATI1-`, among a few lines on installing AncesTree;
  - the Google account your keeper invited. Your keeper shares the family folder with it; Google doesn't tell you when they have, so they'll tell you;
  - your keeper on the phone, or able to message you, for step 6.

1. AncesTree says **Welcome to AncesTree**. Click **Join or start**. Or open **Settings → You and your family → Family folder**.
   <img src="guide/relative-1-welcome.png" alt="The welcome bar, with Join or start" width="800">
2. Copy your keeper's whole message: AncesTree finds the invitation in it. In most message apps, press and hold the message, or right-click it, and choose to copy it.
3. Under **Join your family's AncesTree**, click in the box, press **Ctrl+V**, and click **Use this invitation**.
   <img src="guide/relative-2-invitation.png" alt="Join your family's AncesTree, with the keeper's message pasted" width="800">
4. Sign in to Google with the account your keeper invited (see [Signing in to Google](#signing-in-to-google)).
5. Type a name for this computer, such as *Mak Long's laptop*. The family sees this name. Click **Ask to join**.
   <img src="guide/relative-2-join.png" alt="Join your family's AncesTree, with this computer's name and Ask to join" width="800">
6. AncesTree shows **Waiting to be let in**, with a code of eight letters and numbers. Read the code to your keeper, by phone or message. They let your computer in only if theirs shows the same code.
   <img src="guide/relative-3-code.png" alt="Waiting to be let in, with the code to read to the keeper" width="800">
7. Once your keeper lets you in, the family arrives by itself, photos and stories too. Leave AncesTree running: with many photos, it can take a while. Meanwhile it says **Photos and stories are still arriving**.

If you had already put people into AncesTree yourself, the family replaces them on this computer. What you had is kept in a backup, under **Settings → Backups**: send it to your keeper if it should join the family. Or keep it as a family of its own (see [Several families on one computer](#21-several-families-on-one-computer)).

*If it doesn't work:*

- **That isn't an AncesTree invitation**, or **That invitation isn't whole**: copy the whole message again, from its first line to its last, and paste it again.
- **The family folder isn't shared with … yet**: your keeper hasn't shared it with that Google account. Check that you signed in with the account they invited. If you did, ask them to invite it, then click **Ask to join** again.
- Your keeper sees nothing to let in: your request reaches their computer through the family folder, within a minute or two of you asking. Their **Sync now** fetches it at once.
- You asked to join the wrong family, or your keeper turned your computer away by mistake: click **Leave the family folder…** under **Waiting to be let in**, then join again.

### What your computer may do

Your keeper chooses one of these when letting your computer in, and can change it later:

| Role | What it means |
|---|---|
| **Contributor** | You change the family as you like. Each change waits for your keeper, who looks at it first. |
| **Trusted** | Your changes come in by themselves, unless they clash with your keeper's or take something out. |
| **Viewer** | You see the whole family, but can't change it on this computer. You can add your own words about someone (see [What people say](#what-people-say)), which wait for your keeper. |

What happens to a change, on each kind of computer:

```mermaid
flowchart LR
  C["A change"] --> K["On the keeper's computer: in at once, and on its way to everyone"]
  C --> T["Trusted: comes in by itself, unless it clashes with the keeper's or takes something out"]
  C --> N["Contributor: waits for the keeper, who looks at it first"]
  C --> V["Viewer: only your words about someone, which wait for the keeper"]
```

Some things are the keeper's alone, whatever your role: the kinds of relationship, the titles for uncles and aunts, the towns put on the map by hand, importing spreadsheets, and restoring a backup.

When your keeper changes your computer's role, **Settings** shows a number, and **Settings → You and your family → Family folder** says **Your keeper changed what this computer may do**. Click **Got it** when you've read it. If it becomes a **Viewer** while you have changes of your own, AncesTree keeps them in a backup first (see **Settings → Backups**), then shows the family as your keeper keeps it.

### Your changes

When you change something, the bar at the top says how many of your changes wait for your keeper. AncesTree sends them by itself within a few seconds. **Send now** sends them at once.

<img src="guide/relative-4-changes-waiting.png" alt="The bar at the top, with Send now" width="800">

Your keeper sees them the next time their AncesTree is running. When they bring your changes in, those reach every computer in the family, yours too:

```mermaid
sequenceDiagram
  participant R as Your computer
  participant F as The family folder
  participant K as The keeper's computer
  participant E as Everyone's computers
  R->>R: You change something: it shows here at once
  R->>F: Sent within a few seconds
  F->>K: Waits for the keeper, under Changes waiting
  K->>K: The keeper looks, and ticks what to bring in
  K->>F: What's brought in
  F->>E: Reaches every computer, yours too
  K-->>R: What wasn't taken, with the keeper's note
```

### Your keeper's answer

When your keeper leaves something out, or writes you a note, **Settings** shows a number, and **Settings → You and your family → Family folder** shows **The keeper's answer**: their note, and what wasn't taken. What wasn't taken goes from your computer. Click **Got it** when you've read it.

Your changes wait on your computer on top of the family as your keeper last sent it. When a newer family arrives, a date or a place you changed comes whole, never the keeper's month with your day. Each person and link you changed is checked first: one that can't come in with the keeper's family is as your keeper has it, and **Settings → You and your family → Family folder** says which, until the family next arrives.

<img src="guide/relative-5-answer.png" alt="The keeper's answer: their note, and what wasn't taken" width="800">

### When your keeper moves the family folder

If your keeper makes the family folder again, or moves it to another Google account, your computer finds it and carries on by itself.

If they move it to another Google project, AncesTree asks for your keeper's newest invitation:

1. In **Settings → You and your family → Family folder**, click **Your keeper sent a new invitation?**.
2. Paste the new invitation, and click **Use this invitation**.
3. AncesTree shows the new project's name, and asks first. Click **Move, and sign in again** if your keeper told you they're moving the family, then sign in again.

An invitation your keeper didn't sign can't move your computer.

### When your keeper asks you to keep the family

Your keeper can hand the family to you. **Settings** shows a number, and **Settings → You and your family → Family folder** says your keeper asks you to keep the family, and what that means: you look at relatives' changes and let computers in, the family folder moves to your Google Drive, and you get a recovery code to keep safe.

<img src="guide/relative-6-asked-to-keep.png" alt="Home PC asks you to keep the family, with Accept and Decline" width="800">

Click **Accept** to keep it, or **Decline**. Accepting makes a backup first, then shows your recovery code: write it down, and keep it safe (see [Start the family folder](#start-the-family-folder), step 4).

*If it doesn't work:* if AncesTree says the family is still arriving, wait until it has, then click **Accept** again. If your computer stops before it's done, nothing changes: your keeper still keeps the family, and still asks you. Click **Accept** again.

### Leaving the family

- *What it's for:* taking this computer out of the family folder. The family stays on it as it is, as your own: nothing new arrives, and nothing you change goes to the keeper.
- *Who does it:* a relative, on their own computer.

1. Ask your keeper to remove your computer (see [Remove a computer](#remove-a-computer)).
2. On your computer, open **Settings → You and your family → Family folder**, and click **Leave the family folder…**.
3. Click **Leave**.

You can ask to join again later, with an invitation.

### If the keeper is gone

- *What it's for:* carrying the family on when its keeper has died, is too ill, or has stopped, without handing the family over.
- *Who does it:* one relative, agreed on by the family: its new keeper.
- *Before you start:* on your own computer, open **Settings → Backups**, and click **Back up now**.

The family isn't lost. Each relative's computer in the family folder has all of it: the people, their photos and their stories, as the keeper last sent them.

AncesTree doesn't tell you that the keeper has stopped. It goes on saying **In step**, which means only that your computer has everything the keeper sent. If your changes have waited for weeks, ask after the keeper.

Until the family is carried on, close nothing of the keeper's: not their Google account, nor the family folder in its Drive.

Which way to go, the easiest first:

| What you have | What to do |
|---|---|
| The keeper's computer, and it still opens AncesTree | On it, [hand the family to someone else](#hand-the-family-to-someone-else): to your computer. Nobody joins again. |
| Their recovery code, and their Google account to sign in with | *Be the keeper again*, below. Nobody joins again. |
| Neither | *Start again from your computer*, below. Everyone joins again. |

*Be the keeper again*, in their place:

1. If your computer is in the family folder, leave it: **Settings → You and your family → Family folder**, **Leave the family folder…**, then **Leave**.
2. Follow [Be the keeper on a new computer](#be-the-keeper-on-a-new-computer) from its step 2, with their client's file, their Google account and their code. No client's file? Sign in to [console.cloud.google.com](https://console.cloud.google.com) with their Google account, and make another client in the same project.
3. Make it yours: set up [a Google project](#your-familys-google-project) with your own Google account, then [move the family folder](#move-the-family-folder) to that project and account. Send everyone the new invitation.

*Start again from your computer*, with neither:

1. Ask everyone to write down their changes that still wait for the keeper: those are to be made again.
2. Leave the family folder, as in step 1 above. The family stays on your computer, as your own.
3. Set up [your family's Google project](#your-familys-google-project), and [start the family folder](#start-the-family-folder), with your own Google account. Keep the new recovery code safe.
4. [Invite everyone](#invite-a-relative). On their computers they leave the old family folder, then [join](#join) with your invitation.

People, photos, stories, titles and the places set on the map all come along. What was only on the keeper's computer doesn't: its Trash, its backups, and anything it hadn't sent yet.

*If you're the keeper:* spare them this. Put your recovery code, the client's file, and a note of which Google account it is where someone you trust will find them; or hand the family over while you can.

## 19. For the keeper: start and look after the family folder

- *What it's for:* the family's AncesTree on several computers, kept in step through a folder in your Google Drive, with you looking at each relative's change before it reaches everyone.
- *Who does it:* the keeper.
- *Before you start:*
  - *bring your family in first*, before you start the family folder: it sends the family as it is. If your family is in another AncesTree, such as on your old computer, move it across first (see [Moving the family to another computer](#moving-the-family-to-another-computer)). A family you'll type in yourself can start empty;
  - *choose the Google account carefully*: the family folder lives in its Drive, and you'll need this same account to keep the family on another computer;
  - *allow about 20 minutes* the first time, for the Google project;
  - *a pen and paper, or a printer*, for your recovery code.

The first day, in order:

```mermaid
flowchart TD
  A["Install AncesTree"] --> B["Bring your family in, if it's in another AncesTree"]
  B --> C["Set up the family's Google project, once"]
  C --> D["Start the family folder, and keep the recovery code safe"]
  D --> E["Invite a relative, and send them the invitation"]
  E --> F["Let their computer in, once your codes match"]
  F --> E
```

### Your family's Google project

- *What it's for:* the way your family's computers reach Google Drive: a Google Cloud project of your own, free, set up once. Your relatives sign in through it, and nothing of your family goes through anyone else's.
- *Who does it:* the keeper, once.
- *Before you start:* the Google account that will hold the family folder, in your web browser on your computer.

1. Open the Google Cloud console, [console.cloud.google.com](https://console.cloud.google.com), and sign in with the Google account that will hold the family folder. The first time, agree to Google's terms.
   <!-- picture: guide/project-1-console.png (the Google Cloud console, the first time) -->
2. Make a project. Click the project list at the top, then **New project**. Name it, for example *AncesTree Keluarga Rahman*, and click **Create**. Check that it's chosen in the project list.
   <!-- picture: guide/project-2-new.png (New project, named) -->
3. Switch on Google Drive's API. Open the menu (**☰**), then **APIs & Services → Library**. Search for **Google Drive API**, click it, then click **Enable**.
   <!-- picture: guide/project-3-drive-api.png (Google Drive API, with Enable) -->
4. Describe AncesTree to Google. Open the menu, then **Google Auth platform**, and click **Get started**:
   - **App name**: *AncesTree*. Your relatives see this name when they sign in;
   - **User support email**: your own. Click **Next**;
   - **Audience**: **External**. Click **Next**;
   - **Contact information**: your email again. Click **Next**;
   - tick that you agree to Google's API Services User Data Policy, then click **Continue**, and **Create**.
   <!-- picture: guide/project-4-branding.png (Google Auth platform: App name, User support email) -->
5. Say what AncesTree may do. Under **Google Auth platform**, open **Data Access**, and click **Add or remove scopes**. Tick these two, or paste them under **Manually add scopes**:
   - `https://www.googleapis.com/auth/drive.readonly`
   - `https://www.googleapis.com/auth/drive.file`

   Click **Update**, then **Save**.
   <!-- picture: guide/project-5-scopes.png (Data Access, the two scopes added) -->
6. Put it in production. Open **Audience**, and under **Publishing status**, click **Publish app**, then **Confirm**. Without this, each sign-in ends after a week. Google doesn't need to verify it: it's for your family alone, and up to 100 Google accounts can sign in through it, over the project's whole life.
   <!-- picture: guide/project-6-publish.png (Audience: In production) -->
7. Make its client. Open **Clients**, and click **Create client**. For **Application type**, choose **Desktop app**. Name it *AncesTree*, and click **Create**. Then click **Download JSON**: the client's file goes to your **Downloads** folder.
   <!-- picture: guide/project-7-client.png (the client made, with Download JSON) -->
8. Give it to AncesTree. Open **Settings → You and your family → Family folder**. Under **Start your family's folder, as its keeper**, click **Choose the client's file…**, and choose the file you downloaded. AncesTree keeps it with this family, locked.

   ![Settings → You and your family → Family folder, before the family's Google project is chosen](guide/app-family-folder-project.png)

Keep the client's file somewhere safe, as you keep your recovery code: you'll need it to be the keeper again on a new computer. It isn't your Google password, but share it only with your family: your invitations carry it to them. Google gives the file only as the client is made, so keep the one you downloaded. If it's lost, make another client in the same project. Google also deletes a client nobody has used for six months, after an email to you: as long as one of the family's computers opens AncesTree now and then, it's in use.

*If it doesn't work:*

- If a page in Google's console says something other than these steps do, follow what it says: Google changes its console from time to time.
- **That client is for a web application**: in your Google project, make a client of the **Desktop app** type, and choose its file.

### Start the family folder

- *What it's for:* the family folder itself, in your Google Drive, with your family in it, ready to invite relatives.
- *Who does it:* the keeper, once.
- *Before you start:* your family in this AncesTree (see the start of this section), the client's file chosen (above), and a pen and paper or a printer.

1. Sign in to Google with the account that will hold the family folder (see [Signing in to Google](#signing-in-to-google)).
2. Under **Start your family's folder, as its keeper**, type the family's name, such as *Keluarga Rahman*, and this computer's name, such as *Home PC*.
3. Click **Start the family folder**.
   <img src="guide/keeper-1-start.png" alt="Start your family's folder, as its keeper, with both names typed" width="800">
4. AncesTree shows your recovery code. With it, the client's file and this Google account, you can be the family's keeper again on another computer. Without it, no one can.
   - Click **Print**, or write the code down. Keep it somewhere safe, away from this computer: with your important papers, or in your password manager.
   - Leave a copy with someone you trust, in a sealed envelope: if yours is lost with your computer, theirs lets you be the keeper again on a new one. The family can't be handed over from a computer that's gone; only the code brings it back.
   - When it's safe, click **I've kept it safe**. AncesTree shows the code until you do, then never again.
   <img src="guide/keeper-2-recovery-code.png" alt="Your recovery code, with Print and I've kept it safe" width="416">

*If AncesTree says **Your Google Drive holds a family folder already**:* that Google account holds a family folder from before. Which is it?

| The folder in your Drive is | Do this |
|---|---|
| This family's, from when you kept it on another computer | Click **Cancel**. Don't start another: be its keeper again with your recovery code (see [Be the keeper on a new computer](#be-the-keeper-on-a-new-computer)). |
| Another family's, such as the other side of yours | Click **Start another family's folder**. One Google account can hold several families' folders. |
| You're not sure | Click **Cancel**. The folder's name in Google Drive doesn't say whose it is, so that no one there can tell. If this family has a recovery code from before, use it as in the first line: it opens its own family's folder, and no other's. |

*Lost your recovery code, or someone else may have seen it?* In **Settings → You and your family → Family folder**, click **Lost your recovery code?**, then **Make a new recovery code**, and **Make it**. Keep the new code as you kept the old. Once it's in your Google Drive, the old code opens nothing.

### Invite a relative

- *What it's for:* sending a relative what their AncesTree needs to join your family.
- *Who does it:* the keeper, on the keeper's computer, or on another of yours you've allowed (see [Invite and let in from another of your computers](#invite-and-let-in-from-another-of-your-computers)).
- *Before you start:* the relative's Google account: the address they sign in to Google with.

1. In **Settings → You and your family → Family folder**, under **Invite a relative, by their Google account**, type their Google address, and click **Invite**. AncesTree shares the family folder with that account.
2. AncesTree shows **The invitation to send**: a few lines on installing AncesTree, then the invitation, a long line starting with `ATI1-`. Click **Copy**: it copies all of it.
   <img src="guide/keeper-3-invitation.png" alt="The invitation to send, with Copy" width="608">
3. Paste it into a message or an email to them, with **Ctrl+V**, and send it. Send all of it, as it is: the invitation is long, and a part of it is no use.
4. Ask them to follow [Join your family](#18-for-relatives-join-your-family), and to call or message you when AncesTree shows them a code.

The invitation holds your family's Google project, not your family: only the Google accounts you invite can open the family folder, and you check each computer's code. Send it only to family. To send it again, click **Show the invitation**, under the family's computers.

*If it doesn't work:* if **Copy** says it couldn't copy, click in the invitation's box, press **Ctrl+A** to choose all of it, then **Ctrl+C** to copy it.

### Your own other computers

- *What it's for:* the family on another computer of your own, of any kind, kept in step with the keeper's computer.
- *Who does it:* the keeper, on both computers.
- *Before you start:* AncesTree installed on the other computer.

Your other computer joins much as a relative's does, but it isn't a relative's:

| | A relative's computer | Another computer of your own |
|---|---|---|
| Its Google account | Theirs, which you invite with **Invite** | Your own: no need to invite it |
| The invitation | You send it to them | On the keeper's computer, click **Show the invitation**, and copy it across |
| What you let it in as | **Contributor** is a good start | **Trusted**: what you change there comes in by itself |

1. On the keeper's computer, in **Settings → You and your family → Family folder**, click **Show the invitation**, and **Copy**. Send it to yourself, by email or a message you can open on the other computer.
2. On the other computer, follow [Join](#join): paste the invitation, sign in with your own Google account, name the computer, and click **Ask to join**.
3. On the keeper's computer, open **Settings → You and your family → Family folder**. The request reaches it through the family folder: there's nothing to click until it has, and that can take a minute or two. To fetch it at once, click **Sync now**.
4. Under **Asking to join**, check the code against the other computer's, choose **Trusted**, and click **Let in** (see [Let their computer in](#let-their-computer-in)).

Don't use **Be the keeper again** on your other computer: only one computer keeps the family. Your other computer can invite and let in for it, once you allow it (see [Invite and let in from another of your computers](#invite-and-let-in-from-another-of-your-computers)).

### Let their computer in

- *What it's for:* letting a relative's computer into the family, once you know it's theirs.
- *Who does it:* the keeper, on the keeper's computer, or on another of yours you've allowed (see [Invite and let in from another of your computers](#invite-and-let-in-from-another-of-your-computers)).
- *Before you start:* the relative has asked to join, and you can call or message them.

When a relative asks to join, **Settings** shows a number, and **Settings → You and your family → Family folder** shows their computer under **Asking to join**, with a code. Their request reaches your computer through the family folder, within a minute or two of them asking: **Sync now** fetches it at once.

<img src="guide/keeper-4-asking-to-join.png" alt="Asking to join, with the code and the roles" width="800">

1. Call or message them, and ask them to read you the code on their screen.
2. Let them in only if it's the same code. If it isn't, click **Not this one**, and find out why.
3. Choose what their computer may do: **Trusted**, **Contributor** or **Viewer** (see [What your computer may do](#what-your-computer-may-do)). **Contributor** is a good start: you look at each change first.
4. Click **Let in**.

The family reaches their computer within a few minutes, photos and stories too.

*If it doesn't work:* if you turned a computer away by mistake, its owner leaves and asks to join again (see [Join](#join), *If it doesn't work*).

### Invite and let in from another of your computers

- *What it's for:* inviting a relative, and letting their computer in, from another computer of your own, such as the one you travel with, while the keeper's computer stays at home.
- *Who does it:* the keeper: once on the keeper's computer, then on the other computer whenever you need it.
- *Before you start:* the other computer in the family, signed in with your own Google account (see [Your own other computers](#your-own-other-computers)). When you let someone in, AncesTree running on the keeper's computer.

Any kind of computer can keep the family, and any other of yours can do this for it: a Windows PC, a Mac or a laptop, either way round.

1. On the keeper's computer, in **Settings → You and your family → Family folder**, under **The family's computers**, turn on **May invite and let in for me** beside your other computer. Only your own computers, on your Google account, have it. It's off until you turn it on.
2. On the other computer, open **Settings → You and your family → Family folder**. Within a few minutes it shows **Invite a relative, by their Google account**, as the keeper's computer does. **Sync now** fetches it at once.
3. Invite them as on the keeper's computer (see [Invite a relative](#invite-a-relative)). The invitation is the keeper's computer's own, which it leaves for your other computer.
4. When their computer asks to join, it's under **Asking to join** on your other computer too, with its code. Check the code with them (see [Let their computer in](#let-their-computer-in)), choose what their computer may do, and click **Let in**.
5. Your other computer says it's waiting for the keeper's computer to let them in. The keeper's computer checks that your other computer asked it, and that the code is the one it works out itself, then lets them in at its next round: within a minute while it runs.

Both computers then say so: the keeper's under **What your other computers asked**.

Everything else stays on the keeper's computer: turning a computer away with **Not this one**, changing what a computer may do, reviewing changes, removing a computer, handing the family over, the recovery code, and moving the family folder.

*If it doesn't work:*

- If your other computer says the keeper's computer **isn't running**, AncesTree is closed there, or that computer is off or asleep. Who you let in waits, and their computer with them: they're let in once the keeper's computer runs again.
- If the keeper's computer turned something down, both computers say why. For a code that isn't the one its request gives, call them again: let in only a computer whose code you've checked.
- If your other computer is lost or stolen, click **Remove** beside it on the keeper's computer, which also takes away what it may do. Then change your Google password.
- After you take the family back with the recovery code, or hand it over, your other computer may no longer invite and let in: turn **May invite and let in for me** on again. What it asked before isn't carried out a second time.
- When a new version of AncesTree comes, update the keeper's computer first. A keeper's computer on a version before 0.8.7 turns down what an updated other computer asks, and says so: so after you remove a relative's computer, wait to invite them again, or let in, from your other computer until the keeper's computer has updated too.
- Whether your other computer invited someone before or after you removed their computer is told by the family's record, not by the computers' clocks: an invitation made before the removal never keeps the folder shared with them.

### Changes waiting

- *What it's for:* looking at what a relative changed, and bringing in what you want of it.
- *Who does it:* the keeper.

When a relative changes something, it waits for you, and **Settings** shows a number.

1. Open **Settings → You and your family → Family folder**. Under **Changes waiting**, click **Review** beside their computer.
   <img src="guide/keeper-5-changes-waiting.png" alt="Changes waiting, with Review" width="800">
2. Each change has a tick. Untick what you don't want.
   - A change that clashes with one of yours, or that takes something out, waits for its own tick.
   - Under **To check**, AncesTree asks whether someone new is someone already in the family.
   - A long life story shows only in part: click **All of it** to read the rest, as it comes in whole.
3. Write a note, if you like. It goes to them with a list of what you don't take.
4. Click **Bring in … changes**. Or **Take none**, to take nothing and send only your note. **Not now** leaves it for later.
   <img src="guide/keeper-6-review.png" alt="The review: each change with its tick, a note, and Bring in" width="800">

What you don't take goes from their computer too, a life story included, and they can't get it back there. If some of it's worth keeping, ask them before you answer.

Before anything comes in, AncesTree makes a backup. **Undo** takes back the people, details and links. **Settings → Import** keeps each bringing-in under **Earlier imports**; its **Take back…** undoes all of it, life stories and photos too. What you bring in reaches every computer in the family.

A **Trusted** computer's changes come in by themselves, unless they clash with yours, take something out, or need an answer under **To check**.

*If it doesn't work:* if what they sent can't be read on your computer, the review says so: click **Take none**. They hear that none of it was taken, and can make their changes again.

### Change what a computer may do

- *What it's for:* giving a relative's computer another role: **Trusted**, **Contributor** or **Viewer**.
- *Who does it:* the keeper.

1. In **Settings → You and your family → Family folder**, under **The family's computers**, click **Change role…** beside it.
2. Choose **Trusted**, **Contributor** or **Viewer** (see [What your computer may do](#what-your-computer-may-do)).
3. Click **Change**.

<img src="guide/keeper-9-change-role.png" alt="Change what Mak Long's laptop may do" width="416">

Their computer changes within a minute while it's on, and tells them.

*If it doesn't work:* if their changes are waiting for you, **Change** waits until you've reviewed them (see [Changes waiting](#changes-waiting)), so nothing comes in, or goes, without you seeing it.

### Remove a computer

- *What it's for:* stopping a computer from getting anything new of the family: one that's lost, sold, or no longer the family's.
- *Who does it:* the keeper.

1. In **Settings → You and your family → Family folder**, under **The family's computers**, click **Remove** beside it.
2. Click **Remove** again.

<img src="guide/keeper-7-computers.png" alt="The family's computers, with Change role and Remove" width="800">

AncesTree stops sharing the family folder with that Google account, and gives the family a new key. That computer keeps what it already has, but can't read anything new.

### Hand the family to someone else

- *What it's for:* another of the family's computers keeping the family instead of yours: a relative's, or another computer of your own.
- *Who does it:* the keeper.
- *Before you start:* their computer has joined the family, as any relative's does, and has the newest AncesTree.

1. In **Settings → You and your family → Family folder**, open **Hand the family to someone else?**, and click **Hand the family to someone else…**.
2. Choose their computer, and what yours becomes afterwards: **Trusted**, **Contributor**, **Viewer**, or **Leave the family**.
3. Click **Offer it**.
   <img src="guide/keeper-10-hand-over.png" alt="Hand the family to someone else: who keeps it, and this computer afterwards" width="416">

Until they answer, your computer waits: the family can't be changed on it, and it sends out nothing and reviews nothing. To carry on as before, click **Withdraw the offer**.

When they accept, the family folder moves to their Google Drive, and your computer carries on as you chose. Handed to a computer of your own, the family folder stays where it is, and so does your recovery code. Your family signs in to Google through your Google Cloud project: add them as an **Owner** of it in the Google Cloud console (**IAM & Admin → IAM → Grant access**), so the family no longer depends on your Google account.

*If it doesn't work:* if something is in the way, AncesTree says what: changes waiting for you, say, or their computer still to update itself.

### Be the keeper on a new computer

- *What it's for:* keeping the family on a new computer, when your old one is lost, broken or replaced.
- *Who does it:* the keeper.
- *Before you start:* your recovery code, the client's file (see [Your family's Google project](#your-familys-google-project)), and the Google account that holds the family folder.

1. Install AncesTree on the new computer.
2. Open **Settings → You and your family → Family folder**, click **Choose the client's file…**, and choose your family's Google project's client file.
3. Sign in with the Google account that holds the family folder.
4. Click **The family's keeper, on a new computer?**, type your recovery code, and click **Be the keeper again**.

The family comes back from the family folder. Change nothing until it has arrived: it takes the place of what's here. If your Google account holds several families' folders, the code finds its own. If photos and stories are still arriving, AncesTree says so, and waits for them before it sends anything.

The old computer, if it still runs, stops keeping the family by itself: its **Settings → You and your family → Family folder** says **Another computer keeps the family now**. Click **Leave the family folder…** there, then **Leave**, or [remove AncesTree](#26-removing-ancestree) from it.

*If it doesn't work:* **That recovery code doesn't open …**: check the code, and that you signed in with the account that holds the family folder. Spaces and capitals don't matter. If you made a new code since, only the new one works.

### When the family folder is lost: rebuild it

- *What it's for:* a new family folder, made from your computer, when the old one is gone: deleted from Google Drive past its bin's 30 days, or in a Google account that's lost.
- *Who does it:* the keeper.

Your computer still has every one of the family folder's files.

1. Open **Settings → You and your family → Family folder**. It says **The family folder is gone from Google Drive**.
2. Click **Rebuild the family folder**, then **Rebuild it**.

<img src="guide/keeper-8-rebuild.png" alt="The family folder is gone from Google Drive, with Rebuild the family folder" width="800">

A new family folder is made from this computer, with the same family, keys and history, and shared again with each relative's Google account. Their computers find it and carry on by themselves: nobody joins again.

*If it doesn't work:* if the old folder is only in Google Drive's bin, take it out there instead of rebuilding.

### Move the family folder

- *What it's for:* keeping the family folder in another Google account, or reaching it through another Google project.
- *Who does it:* the keeper.

1. Open **Settings → You and your family → Family folder**, and click **Move the family folder to another Google account or project?**.
2. Click **Another Google account…**, and sign in with that account in your browser. Or click **Another Google project's client file…**, choose the new project's client file, and sign in.
3. Click **Rebuild it here**.

The old folder goes to Google Drive's bin, and relatives' computers follow the new one. After a move to another Google project, send relatives the new invitation (**Show the invitation**): their AncesTree asks for it.

Your recovery code stays the same, but its sheet names the old account or project: write the new one on it.

*If it doesn't work:* if AncesTree can't put the old folder in the bin, it says so: delete it in Google Drive yourself, then click **I've deleted it**.

### Copies for those without AncesTree

For relatives on Android phones or tablets, or anyone who won't install AncesTree on their computer, make a [view-only copy](#a-copy-for-phones).

---

# Part 4: Look after AncesTree

## 20. Backups

A backup holds everything: people, links, photos, stories and settings. AncesTree makes one each day by itself while it runs, and you can make one whenever you like.

Backups are kept for 3 months: the daily ones, those you make, and those AncesTree makes before an import or a restore. Older ones go to your computer's bin, the Recycle Bin on Windows, the Bin on a Mac or the Trash on Linux, where you can still put one back until it's emptied. The newest 3 always stay, however old, so a family you haven't opened for months keeps its backups. A backup you add from elsewhere is kept for 3 months from when you add it. To keep one longer, download it.

The backups are kept in AncesTree's own folder, so they go if AncesTree is removed with its families: on Windows its uninstaller keeps them in `Documents\AncesTree backups` first, and on a Mac or Linux they go to the Bin with the folder. Before that, you can save them anywhere (see [Removing AncesTree](#26-removing-ancestree)).

Open **Settings → Backups** to see them all.

![Backups in Settings](guide/app-settings-backups.png)

| To | Do this |
|---|---|
| Make a backup now | Click **Back up now**. |
| Keep one longer than 3 months | Click the download arrow beside it, and keep the file somewhere safe. |
| Copy a backup somewhere safe | Keep copies in another place (below), or click the download arrow beside one: it goes to your **Downloads** folder, and **Show in folder** shows it there. |
| Check a backup | Click the double tick beside it. AncesTree reads all of it, every file against its checksum, and restores nothing. |
| Bring in a backup from elsewhere | Click **Add a backup file…**, and choose the file. A locked copy asks for its password. |
| Go back to a backup | Click **Restore…** beside it, then **Replace everything**. |

Restoring replaces everything in the family with what the backup holds. Everything as it is just before is backed up first, so you can always go back. A backup of another family on this computer can't be restored into this one.

A backup is checked as a change in the app is, before anything is replaced: every date and place, and every link. One whose family doesn't hang together, with a date that can't be read, a loop of parents, or a child with three birth parents, is refused, saying what's wrong, and nothing changes. Checking a backup, with its double tick, says the same.

On a relative's computer, restoring is the keeper's alone, so **Restore…** isn't there: the family comes from the family folder. To look inside a backup, download it, then add it as a family of its own.

### Copies in another place

- *What it's for:* copies of the backups away from this computer's own disk, so that losing the computer doesn't lose them too.
- *Who does it:* the keeper, and anyone keeping a family on one computer.
- *Before you start:* a USB stick or disk, or a folder that OneDrive, Dropbox or Google Drive keeps; and a password to lock the copies with.

1. In **Settings → Backups**, under **Copies in another place**, click **Choose a place…**.
2. Choose a place AncesTree found, such as a USB stick or OneDrive's folder. Or choose **Another folder**, and type where it is, such as `E:\AncesTree backups`.
3. **Lock the copies with a password** is ticked. Keep it so, above all for a folder OneDrive, Dropbox or Google Drive keeps: anyone who gets a copy then can't read it. Type a password of 10 characters or more, twice. AncesTree doesn't keep it, so keep it with your recovery code.
4. Click **Copy them there**.

![Copies in another place, in Settings → Backups](guide/app-copies-elsewhere.png)

From then on, each backup is copied there as it's made, into a folder named `AncesTree` and the family's id. The copies are kept as the backups are: for 3 months, the newest 3 always. Older ones go to the bin too. Where there's none, as on a USB stick on Windows, they stay, and **Settings → Backups** says so: delete them yourself if you like.

To bring a copy back: **Add a backup file…**, choose it, and type its password if it's locked.

*If it doesn't work:* when the place isn't there, a USB stick taken out say, Settings says **… can't be reached: is its disk plugged in?**. Plug it in: the copies catch up by themselves.

### Moving the family to another computer

- *What it's for:* the family on a new computer, from your old one.
- *Who does it:* everyone, in their own way, below.

- *The keeper, with a family folder:* see [Be the keeper on a new computer](#be-the-keeper-on-a-new-computer). The family comes from the family folder.
- *A relative:* install AncesTree on the new computer and [join](#18-for-relatives-join-your-family) again, with the invitation. Ask your keeper to remove your old computer.
- *Anyone without a family folder:*
  1. On the old computer, open **Settings → Backups**, click **Back up now**, then the download arrow beside the new backup. Copy the file to a USB stick.
  2. On the new computer, install AncesTree, open **Settings → Backups**, click **Add a backup file…**, and choose the file from the USB stick.
  3. Click **Restore…** beside it, then **Replace everything**.

  Or, on the new computer, click the family's name at the top, then **Add a family…** and **Add one from a backup…**: the family opens with the backup restored.

### When something is lost

Which way to go, by what's lost:

```mermaid
flowchart TD
  Q{"What's lost?"}
  Q --> A["A relative's computer"]
  A --> A1["Install AncesTree on another, paste the invitation, and ask to join"]
  Q --> B["The keeper's computer"]
  B --> B1["On another: the client's file, sign in, and Be the keeper again with the recovery code"]
  Q --> C["The family folder in Google Drive"]
  C --> C1["On the keeper's computer: Rebuild the family folder"]
  Q --> D["The recovery code"]
  D --> D1["On the keeper's computer: Make a new recovery code"]
  Q --> E["The family's Google project"]
  E --> E1["Set up a new one, then move the family folder into it"]
```

| What's lost | What to do |
|---|---|
| A relative's computer | On another computer, install AncesTree, paste the invitation, and ask to join. The keeper lets it in. |
| The keeper's computer | On another computer, give AncesTree the family's Google project's file, sign in, and **Be the keeper again** with the recovery code. |
| The family folder in Google Drive | On the keeper's computer, **Rebuild the family folder**. Relatives' computers follow it. |
| The keeper's computer, and the family folder | On another computer, restore the newest backup: a copy kept in another place, or one a relative makes and sends you. Then start a new family folder, and invite everyone again. Relatives leave the old family folder, and join with the new invitation. |
| The family's Google project | Set up a new one, then [move the family folder](#move-the-family-folder) into it. Relatives paste the new invitation. |
| The keeper | A relative carries the family on, from their own computer: see [If the keeper is gone](#if-the-keeper-is-gone). |
| The recovery code | On the keeper's computer, **Make a new recovery code**. |
| A change brought in by mistake | **Undo**, or **Take back…** under **Earlier imports**. Or restore an earlier backup on the keeper's computer: it reaches everyone. |

## 21. Several families on one computer

AncesTree can keep several families on one computer, such as your mother's side and your father's. Each is completely apart: its own people, photos, stories, backups and family folder. Nothing of one ever shows in another.

<img src="guide/app-families.png" alt="The family's name at the top, with its menu open" width="560">

### Adding a family

- *What it's for:* another family on this computer, kept apart from the first.
- *Who does it:* everyone.

1. Click the family's name at the top left of the window.
2. Click **Add a family…**.
3. Type its name, and click **Add and open it**. Or click **Add one from a backup…**: it opens with the backup restored.

- Opening another family takes about half a minute: AncesTree keeps the open one in step once more, closes it, and opens the other. Undo starts afresh.
- Only the open family keeps in step with its family folder. The others catch up when you open them, and relatives' changes wait for you meanwhile.
- Each family has its own family folder, or none. You can keep one family, and be a relative in another, each with its own invitation and Google account.

**Settings → You and your family → Families** lists them all:

| To | Do this |
|---|---|
| Open one | Click **Open** beside it. |
| Rename one | Click **Rename…**. Only this computer sees the name. |
| Remove one from this computer | Click **Remove…**, then **Remove**. It goes to the Trash for 30 days, then it's deleted. The family that's open can't be removed: open another first. |
| Bring one back | Under **In the Trash**, click **Put back** beside it. |

![Families, in Settings → You and your family](guide/app-settings-families.png)

If you keep a family's family folder, removing it from this computer means nothing you change reaches relatives, and their changes wait. To be its keeper again on another computer, you need your recovery code, the client's file of its Google project, and the Google account that holds its family folder (see [Be the keeper on a new computer](#be-the-keeper-on-a-new-computer)).

### The example family

- *What it's for:* looking around a ready family, before your own or beside it: about 65 made-up people over six generations, with drawn portraits, life stories, what people say about them, and places from Kelantan to Singapore and Melbourne. Every view has something to show.
- *Who does it:* everyone.

1. Click the family's name at the top left of the window, then **Add a family…**.
2. Click **The example family**. AncesTree opens it as a family of its own: nothing of it ever mixes with yours.

On a new computer, **Look around first** in the welcome bar does the same.

![The example family, open: its portraits on the tree, and the bar saying its people are made up](guide/app-example-family.png)

- A bar at the top says it's the example family, with **Back to** your own family.
- Change anything you like in it: it's there to try things on. Once it's on your computer, **Add a family…** offers **Open the example family** instead.
- It can't start or join a family folder: that's for your own family. Go **Back to** it first.
- To take it away, remove it as any other family, in **Settings → You and your family → Families**. Your own family stays as it was.

## 22. Updates

AncesTree updates itself, and installs only updates signed by its maintainer. **Settings → About** gives its version, and its engine's, which are always the same; if they ever aren't, it says what to do:

```mermaid
flowchart TD
  A["AncesTree starts, or a day passes"] --> B{"A new version?"}
  B -->|"No"| Z["Nothing to do"]
  B -->|"Yes"| C["Fetched in the background"]
  C --> D{"Signed by AncesTree's maintainer?"}
  D -->|"No"| X["Not installed"]
  D -->|"Yes"| E["A bar says it's ready"]
  E --> F["Installed when you click Restart to update, or at the next start"]
```

- *What it's for:* AncesTree's newest version on your computer.
- *Who does it:* AncesTree, by itself. You only choose when.

1. When there's a new version, a bar at the top says **A new version of AncesTree is ready**. Click **What's new** to see what it brings.
2. Click **Restart to update**. Or carry on: it updates itself the next time AncesTree starts. On a slow line it may open your family first, and offer the new version a little later.

If it says **It couldn't be installed**, your family is just as it was: click **Restart to update** again later.

<img src="guide/update-ready.png" alt="The bar: A new version of AncesTree is ready, with What's new and Restart to update" width="800">

To look for a new version yourself, right-click the icon by the clock and choose **Check for updates**. Or open **Settings → About** and click **Check for updates**.

<img src="guide/desktop-settings-about.png" alt="Settings → About: the version, Check for updates, and the folders" width="800">

## 23. Keep your computer safe

- *What it's for:* keeping your family safe if someone gets hold of your computer. The family folder in Google Drive is locked, but on each computer the family is kept as it is: anyone who has your computer can read it, unless its disk is locked.
- *Who does it:* everyone, on their own computer. Many new computers lock the disk already.
- *Before you start:* a safe place for the recovery key your computer gives you.

To check, and to switch it on:

- *Windows 11 Home:* click **Start**, then **Settings → Privacy & security → Device encryption**, and switch it **On**. If it isn't there, your computer can't do it.
- *Windows 10 or 11 Pro:* click **Start**, type **Manage BitLocker**, open it, and click **Turn on BitLocker**.
- *Mac:* open **System Settings → Privacy & Security → FileVault**, and click **Turn On**.

When you switch it on, you're given a recovery key. Keep it as safely as the keeper's recovery code: without it, a forgotten password loses everything on the computer.

Give your computer a password too, so that no one else can sign in to it.

## 24. Where AncesTree keeps the family

AncesTree keeps everything in one folder:

| Your computer | The folder |
|---|---|
| Windows | `%LOCALAPPDATA%\app.ancestree.desktop` |
| Mac | `~/Library/Application Support/app.ancestree.desktop` |

To open it on Windows, copy its name into the address bar of File Explorer and press **Enter**. On a Mac, in Finder, choose **Go → Go to Folder…**, paste its name and press **Return**.

Inside it:

- `family`, `backups` and `neo4j`: the first family's photos, life stories and settings; its backups; and its database. In `family`, `exports` keeps each view-only copy you make, besides the one in **Downloads**: delete those you don't need, above all any with no password;
- `families`: each family added since, in a folder of its own, with the same three inside;
- `maps`: the world's map and the countries you've downloaded, for every family. It can be the biggest: to make it smaller, click **Remove** beside a country in **Settings → Map**;
- `removed`: families removed from this computer, for 30 days;
- `families.json`: the list of the families, and which one is open;
- `uninstall.ini`, on Windows: a note for AncesTree's uninstaller, of the families and where their backups are (see [Removing AncesTree](#26-removing-ancestree));
- `logs`: notes AncesTree keeps of what it did. If something goes wrong, your keeper may ask for this folder.

**Settings → About** shows where the open family's folders are.

On a few Windows computers, the program that runs the database can't be in this folder: where your Windows user name is in letters it can't read there, such as Chinese or Jawi. It's then in `C:\ProgramData`, in a folder named `AncesTree-` and some letters and numbers. It holds nothing of your family, and removing AncesTree leaves it: delete it yourself afterwards.

## 25. When something goes wrong

| What you see | What to do |
|---|---|
| **AncesTree needs the internet this once, to fetch its database** | Connect to the internet. AncesTree tries again by itself. |
| **AncesTree's engine isn't answering.** | Click **Try again**: it may have been starting again. What you typed is still in the form. If it says the same again, do as for **AncesTree's engine stopped**, below. |
| **AncesTree's engine stopped**, or **Can't reach the database** | Right-click the icon by the clock and choose **Quit AncesTree**. Then open AncesTree again. Nothing is lost: your family is safe on the disk. If it happens again, send your keeper the `logs` folder (see [Where AncesTree keeps the family](#24-where-ancestree-keeps-the-family)). |
| **No one is here.** (on the tree, with a backup named) | If you didn't take everyone out yourself, the family's database on this computer was lost: don't begin again. With a family folder, the family comes back by itself. Without one, click **Restore…** beside that backup in **Settings → Backups**. |
| The window has gone | AncesTree is still running. Click its icon by the clock. On a Mac, you can also click AncesTree in the Dock. |
| No icon by the clock | On Windows, click the small **^** arrow beside the clock: the icon may be hidden there. If it isn't, AncesTree isn't running: open it from **Start** (Windows) or **Applications** (Mac). |
| **That isn't an AncesTree invitation**, or **That invitation isn't whole** | Copy your keeper's whole message again, from its first line to its last, and paste it again. |
| **The family folder isn't shared with … yet** | Check that you signed in with the account your keeper invited. If you did, ask your keeper to invite it, then click **Ask to join** again. |
| **This family has no Google project to sign in through yet** | A relative: paste your keeper's invitation. The keeper: choose your project's client file (see [Your family's Google project](#your-familys-google-project)). |
| **Your family's Google project has changed** | Ask your keeper for their newest invitation. Paste it under **Your keeper sent a new invitation?**, then sign in again. |
| **That client is for a web application** (the keeper) | In your Google project, make a client of the **Desktop app** type, and choose its file. |
| **Both boxes need ticking on Google's page** | Sign in again, and tick both boxes. |
| **The sign-in to Google has ended: sign in again** | Open **Settings → You and your family → Family folder**, and click **Sign in with Google**. |
| **That was …**, and this computer's family folder is with another account | You signed in with another Google account. Sign in again, and on Google's page choose the account it names. If your browser keeps choosing the other one, click **Sign in with Google**, right-click **Open it** beside it, and copy the link. Paste it into a private window (**Ctrl+Shift+N**; on a Mac, **Shift+Command+N**), and sign in there afresh. |
| **No internet just now** | Nothing to do: AncesTree tries again every minute. |
| **What answered wasn't Google** | This Wi-Fi, such as a hotel's or an office's, most likely wants you to sign in or agree to something first. Open any web page in your browser, and do what it asks. AncesTree then carries on by itself. |
| **AncesTree couldn't check Google's certificate on this computer** | Check that the computer's date and time are right: let it set them automatically. If they are right and it stays, send your keeper the `logs` folder (see [Where AncesTree keeps the family](#24-where-ancestree-keeps-the-family)). |
| **Photos and stories are still arriving** | Leave AncesTree running: the family comes when they have. |
| **The family folder isn't shared with this Google account any more** | Ask your keeper. If they started the family folder again, they'll send a new invitation: click **Leave the family folder…**, then join with it. |
| **The family's database on this computer was gone, and a new one was made** | Nothing to do: AncesTree brought the family back from the family folder. If you had changed something here since it was last in step, make it again. |
| **Photos or stories missing here** | Some have gone from this computer though nobody took them out, and there's no copy here to put back. Nobody else's have gone. If you moved AncesTree's `family` folder or the `people` folder in it, put it back where it was. Otherwise the keeper can restore a backup that has them. |
| **This computer was removed from the family** | Your keeper removed it. What's on it stays, but nothing new arrives, and it can't be changed. To change it as your own, [leave the family folder](#leaving-the-family). To be in the family again, leave it, then ask your keeper for the invitation. |
| **This computer's part can't be opened here** | Read what's under it. If it says that AncesTree tries again by itself, another program is most likely using its files: wait a few minutes, and if it stays, close AncesTree and the other program, then open AncesTree again. If it says to leave the family folder, its files are damaged, or were copied from another computer or another Windows user: click **Leave the family folder…**, then **Leave**. Then join again, or, as the keeper, be the keeper again with your recovery code. |
| **The family's record carries on from an earlier point than this computer has** (a relative) | Nothing new reaches this computer, most likely as your keeper came back on a new one. Click **Leave the family folder…**, then **Leave**, and join again with your keeper's invitation. If you had changed something here that the keeper hadn't brought in, make it again. |
| **This computer's disk is full** | Make some room on it: empty its bin, or move big files to another disk. AncesTree carries on by itself. |
| **Another computer keeps the family now** (the keeper) | You became the keeper on another computer with your recovery code. Keep the family there. Click **Leave the family folder…** here, then **Leave**. |
| **The family folder can't be found in your Google Drive** (the keeper) | If it's in Google Drive's bin, take it out. If it's gone, click **Rebuild the family folder** (see [When the family folder is lost](#when-the-family-folder-is-lost-rebuild-it)). |
| **The family's old folder is still in Google Drive** (the keeper) | Delete the old family folder in Google Drive, then click **I've deleted it**. |
| **The family folder was made through another Google project** (the keeper) | It was made before your family had its own project. Click **Rebuild the family folder**: relatives' computers follow it. |
| **That recovery code doesn't open …** (the keeper) | Check the code, and that you signed in with the account that holds the family folder. Spaces and capitals don't matter. If you made a new code since, only the new one works. |
| **Your Google Drive holds a family folder already** (the keeper) | See [Start the family folder](#start-the-family-folder): if it's this family's, use your recovery code; if it's another family's, click **Start another family's folder**. |
| **What … sends you couldn't be fetched just now** (the keeper) | Nothing to do: the rest of the family is in step, and AncesTree tries again every minute. If it stays, tell whoever looks after AncesTree. |
| **That backup is of …, not …** | It's another family's backup. Open that family to restore it, or add it as a family of its own (see [Several families](#21-several-families-on-one-computer)). |
| **That password doesn't open this backup** | Check the password the copies were locked with. Capitals matter. |
| **The archive's graph.json doesn't hang together: …** (a restore) | The backup's family breaks the tree's rules: it says who and how. Restore an earlier backup, or put it right in the family it came from and back it up again. |
| **…'s link to … can't come back: …** (the Trash) | That one link stays out, as the tree's rules now refuse it. The rest came back. Link them again in the right way, if it should be there. |
| **This can't be undone any more: …** | Something changed since, or part of it would break the tree's rules. Nothing was undone. Put it right by hand. |
| **What this computer changed about … can't be read**, or **A link made on this computer stays out** (a relative) | That change couldn't come in with your keeper's family, so it's as your keeper has it. Make it again, if it's still wanted. |
| **… can't be reached: is its disk plugged in?** (Backups) | Plug in the USB stick or disk that holds the copies. They catch up by themselves. |
| A photo won't go in | Photos can be up to 20 MB. Try a smaller copy. |
| Something else | Note what it says, and tell your keeper. |

## 26. Removing AncesTree

- *What it's for:* taking AncesTree off a computer, with the backups safe.
- *Who does it:* everyone, on their own computer.
- *Before you start:* if you're leaving the family, ask your keeper to remove your computer, and [leave the family folder](#leaving-the-family) first.

### What goes, and what comes back

Removing AncesTree never touches the family folder in Google Drive, or the family's other computers. On this computer you choose whether its families go too: their people, photos, life stories, settings and backups.

| This computer | Its families kept, then AncesTree installed again | Its families deleted, then AncesTree installed again |
|---|---|---|
| A relative's | It carries on as before. | It joins again as a new computer: paste the invitation, and ask to join. Ask your keeper to remove the old one. |
| The keeper's | It carries on as before. | On this computer or another: give AncesTree the family's Google project's client file, sign in with the keeper's Google account, and **Be the keeper again** with the recovery code. Without the recovery code, no computer can keep that family folder again. |
| One without a family folder | It carries on as before. | Bring the family back from a backup: one kept in `Documents\AncesTree backups`, or elsewhere (see [Moving the family to another computer](#moving-the-family-to-another-computer)). |

So on the keeper's computer, before its families go: have the recovery code, the client file and the Google account to hand, or [hand the family to someone else](#hand-the-family-to-someone-else) first.

### Remove AncesTree from this computer

- *What it's for:* removing AncesTree with everything said first, on every system. On a Mac or Linux, it's the only way that removes the families too.
- *Who does it:* everyone.

1. Open **Settings → About**, and click **Remove AncesTree from this computer…**. It says what goes and what stays.
2. To keep the backups somewhere first, click **Save the backups to a folder…**. Choose a USB stick, **Documents** or **Another folder**, and click **Save them there**. Each family's backups go into a folder of its name, in `AncesTree backups`; those of a family in the Trash, removed less than 30 days ago, into a folder of its name and "(removed)".
3. *On the keeper's computer:* tick the three things you have: **I have my recovery code**, **I have my Google project's client file** and **I can sign in to the keeper's Google account**. Lost the client file? **Save it again…** puts it in your Downloads folder. Or click **Hand the family to someone else…** instead, and come back once their computer keeps the family.
4. *On a relative's computer:* if your changes wait for the keeper, click **Send now**. Ask your keeper to remove this computer, or click **Leave the family folder…**.
5. Click **Remove AncesTree and its families**, or **Keep the families on this computer**:
   - *On Windows:* AncesTree closes, and its uninstaller opens (below), with the families' box ticked or not.
   - *On a Mac or Linux:* **Start when I sign in** goes off, and AncesTree quits. With its families, AncesTree's folder goes to the Bin (the Trash on Linux), where you can still take it out. Then drag AncesTree from **Applications** to the Bin; on Linux, delete the AppImage.

### Windows' uninstaller

1. Click **Start**, then **Settings → Apps → Installed apps**. Click **…** beside AncesTree, then **Uninstall**. Or start it from **Remove AncesTree from this computer…**, above.
2. The uninstaller says what goes, and asks:
   - **Also delete the families from this computer: their people, photos, life stories, settings and backups.** Leave it unticked to keep them, for if you install AncesTree again.
   - **But keep the backups: move them to Documents\AncesTree backups.** Ticked as it opens: each family's backups go into a folder of its name there first, and those of a family in the Trash into one of its name and "(removed)", such as `Keluarga Contoh (removed)`. Untick it too only if the backups are to go with the families.
3. On the keeper's computer, it also says what keeping the family again needs, and whether any of its backups was copied to another place in the last 7 days.
4. Click **Uninstall**.

<!-- picture: guide/windows-6-uninstall.png (the uninstaller, with Also delete the families and But keep the backups) -->

- Copies of the backups kept in another place, such as a USB stick or OneDrive, are never touched.
- If a backup can't be kept in Documents, the families stay on the computer, as they are, and the uninstaller says so.
- The same page appears if you install a new version over an old one and choose to uninstall the old one first. Leave the families' box unticked there. An update never shows it.
- To bring a backup back once AncesTree is installed again: **Settings → Backups → Add a backup file…**, or the family's name at the top, then **Add a family…** and **Add one from a backup…**, and choose it in `Documents\AncesTree backups`.

### On a Mac, by hand

1. Right-click AncesTree's icon in the menu bar, and untick **Start when I sign in**.
2. Choose **Quit AncesTree**.
3. Drag AncesTree from **Applications** to the Bin.

The families stay in AncesTree's folder (see [Where AncesTree keeps the family](#24-where-ancestree-keeps-the-family)) until you delete that folder too.

## 27. Linux

AncesTree also runs on Linux, on a 64-bit Intel or AMD computer. Everything in this guide is the same, except:

- *Installing:* download `AncesTree_<version>_amd64.AppImage` from the [latest release](https://github.com/khilfi/ancestree/releases/latest). Put it where it will stay, for example in a folder named `Applications` in your home folder: AncesTree starts itself from there when you sign in. Right-click it, choose **Properties**, and switch on **Executable as Program** (on older Linux, tick **Allow executing file as program**). Or, in a terminal: `chmod +x AncesTree_*_amd64.AppImage`. Then double-click it.
- *If nothing happens:* run it from a terminal. If it mentions FUSE, install it: `sudo apt install libfuse2t64` on Ubuntu 24.04 or newer, or `sudo apt install libfuse2` on Ubuntu 22.04.
- *The icon by the clock* is in the top bar or panel, if your desktop shows such icons. On GNOME, add the **AppIndicator** extension. Clicking the icon may only open its menu: choose **Open AncesTree**.
- *The folder* is `~/.local/share/app.ancestree.desktop`.
- *Copies in another place:* AncesTree finds disks under `/media` and `/run/media`.
- *Locking the disk:* choose to encrypt the disk when you install Linux. Most kinds of Linux can't switch it on afterwards.
- *Removing AncesTree:* **Settings → About → Remove AncesTree from this computer…** (see [Removing AncesTree](#26-removing-ancestree)): with its families, AncesTree's folder goes to the Trash. Or by hand: untick **Start when I sign in**, choose **Quit AncesTree**, and delete the AppImage.
