# AncesTree's privacy policy

AncesTree is a family-history app that runs on your own computer. This page says what it does with your family's data, and with your Google account if your family keeps its AncesTree in step through Google Drive. It's the same for every family that uses AncesTree.

## On your computer

Your family (its people, links, addresses, life stories and photos) is kept on your computer, in AncesTree's own database and data folder. AncesTree has no servers, and nothing about your family is ever sent to its maintainer. It has no advertising, no tracking and no usage reports. A computer that keeps several families keeps each apart, with a database and folders of its own.

These files aren't locked: anyone who can use your computer as you can read them. Switch on your computer's disk encryption; the [user guide](GUIDE.md#23-keep-your-computer-safe) says how.

If you choose to keep copies of your backups in a second place, such as a USB stick or a folder a cloud service keeps, they go where you choose, and can be locked with a password that AncesTree keeps nowhere.

## What AncesTree asks the internet for

**On its own**, and with nothing about your family in it:

- whether there's a new version, and the new version itself, from this repository on GitHub: at each start, and daily while it runs;
- its database, the first time it starts: Neo4j from neo4j.org, and Java from Eclipse Adoptium's releases on GitHub;
- the world's map, the first time you open the map, from this repository's releases on GitHub.

**Only when you choose it:**

- **More map detail**, a country or a state at a time, from this repository's releases on GitHub.
- **Looking up an address online.** When you ask for it, AncesTree sends the address you typed, and its country, to [Photon](https://photon.komoot.io/), a free search of OpenStreetMap run by komoot. No name goes with it. AncesTree shows you exactly what will be sent first, unless you've told it not to ask. You can set it never to look addresses up.
- **The map's online detail**, in **Settings → Map**, off unless you turn it on. AncesTree then asks [OpenFreeMap](https://openfreemap.org/) for the parts of the map no pack on your computer has, as you look at them.
- **The family folder**, through Google Drive: see below.

Whoever answers sees your computer's internet address, as with any website, and what was asked for: which country's map, which part of the map, or which address.

## The family folder, through Google Drive

A family can keep its AncesTree in step on several computers through a private folder in the keeper's Google Drive. Each family reaches Google through **its own Google project**, which its keeper sets up and owns: the name you see on Google's page when you sign in is the one your keeper gave it. AncesTree's maintainer has no part in any family's project, and sees nothing of what goes through it. The keeper's invitation, which relatives paste into AncesTree to join, carries that project's sign-in details and the family's id, and nothing of the family.

If you use it, you sign in to Google from AncesTree, and Google asks you to allow two things:

- **See and download all your Google Drive files** (`drive.readonly`). AncesTree looks only for its own folders, by their names, and reads only the family folder and the small folders each relative's AncesTree keeps for sending its changes to the keeper. It doesn't open anything else in your Drive.
- **See, edit, create and delete only the specific Google Drive files you use with this app** (`drive.file`). AncesTree changes only the files it makes itself.

AncesTree also asks Google for your account's email address, to show who is signed in and to share the family folder.

Everything AncesTree puts in Google Drive is encrypted on your computer first, with the family's own keys, which only the family's computers can unlock. Google keeps the files, and can see their sizes, their dates and which accounts share them, but can't read them, and no file or folder name says anything about your family.

**Who in the family sees what.** Every computer the keeper lets in holds the whole family. Your Google email address is seen by your family's keeper, and, when the keeper brings in a change you sent, by the family's other computers too, beside that change under **Who changed this**. If the family is handed to a new keeper, they get the addresses of everyone in the family folder. The keeper's own address is seen by everyone who joins, as the family folder is shared from it. AncesTree gives your address to no one else, and nothing else from your Google account to anyone.

Your Google sign-in is kept on your computer, protected for your Windows user (on macOS and Linux, in a file only you may read). AncesTree uses it only to reach the family's folders.

AncesTree's use and transfer of information received from Google APIs adheres to the [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy), including the Limited Use requirements.

You can sign out in AncesTree, in **Settings → You and your family → Family folder**, at any time, or leave the family folder there: AncesTree then forgets your sign-in on that computer. To take AncesTree's access away from your Google account on every computer at once, remove it at [myaccount.google.com/permissions](https://myaccount.google.com/permissions).

## How long things are kept, and what deleting does

- **Someone moved to the Trash** can be brought back for 30 days, and is then deleted from the tree's folder the next time AncesTree starts.
- **Backups** are kept for 3 months, and the newest three always. Someone deleted stays in the backups made before.
- **A photo you remove or replace**, and a picture taken out of a story, stays in that person's folder and in the family folder.
- **The family folder** keeps its earlier, encrypted files until the keeper rebuilds it or deletes it from Google Drive.
- **A computer that is removed or leaves** keeps the family as it had it, and gets nothing new.
- **Copies you make**, such as view-only copies and spreadsheets, stay in AncesTree's `exports` folder until you delete them. One you've sent can't be taken back.
- **Removing AncesTree** can delete all of its families from your computer. It asks, and offers to keep the backups.

## The people in the tree

Your family decides what to write down about its people, and who sees it. AncesTree's maintainer can't see, correct or delete any of it. If you're in someone's tree and want to see what it says, have it corrected, or be taken out, ask the family's keeper.

If you write about others, please ask living relatives first, and a parent for a child; and think twice about health, religion and home addresses. A view-only copy can leave living people's details out, and be locked with a password.

If a computer with your family on it is lost, ask your keeper to remove it at once, and change your Google password.

## Questions

Ask in this repository's issues: [github.com/khilfi/ancestree/issues](https://github.com/khilfi/ancestree/issues). Anyone can read them, so leave out names, addresses, pictures and logs.
