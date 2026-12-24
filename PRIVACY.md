# wordbot privacy policy

Last updated: 23 December 2026

wordbot is a Discord bot that turns the Wordle app's daily group summaries into stats
for the server they're posted in. This page says what it stores, why, where, for how
long, and how to have it removed. wordbot is a personal project run by its developer
([adedeji-adeboyejo on GitHub](https://github.com/adedeji-adeboyejo/wordBot)); it isn't
made by, or connected with, The New York Times or Discord.

## What wordbot stores

Only for servers where an admin has run `/wordbot setup`, and only from the one channel
that admin picked:

| What | Why |
| --- | --- |
| The server's ID, the Wordle channel's ID, the timezone chosen in setup, and how far wordbot has read the channel | To know which channel to read and which day each summary is for |
| The Wordle app's summary messages, as Discord sends them: the text, when it was posted, and the players it mentions (their Discord user ID, username and display name) | A raw copy, so the stats can be rebuilt if wordbot's code changes |
| For each day: the puzzle number, the group's streak, and the players' display names | To show the day's results with the right names |
| For each player each day: their score (number of guesses, or a fail), whether they solved it, and whether they had the day's best score (a crown) | To work out the stats: averages, streaks, crowns and leaderboards |
| If you ran `/wordbot forget-me`: your user ID and the names you were shown by, marked as opted out | So wordbot keeps leaving you out |

wordbot does **not** read or store anything else: no messages from people, no other
channels, no direct messages, no voice, no email addresses, and no data from the Wordle
game itself beyond what the Wordle app posts in the channel.

Its logs record server IDs, message IDs and what happened (for example, "saved"),
never names or message text, and are deleted after 14 days.

## Who can see it

- Anyone in the server can see that server's stats through wordbot's commands. Stats
  from one server are never shown in another.
- The developer can see the stored data, to run and fix wordbot.
- It's stored with Amazon Web Services (AWS), which hosts wordbot.

wordbot's data isn't sold, shared with anyone else, used for advertising, or used to
train AI models.

## Where and for how long

Everything is stored in AWS's Canada (Central) region, encrypted at rest. It's kept
for as long as wordbot is in the server, so the all-time stats stay complete, until
someone asks for it to be removed as below.

## Removing your data

- **Your results in one server:** run `/wordbot forget-me` there. wordbot deletes your
  results and your name from that server's stats and stops counting your games. Run
  `/wordbot remember-me` to undo it: your history is imported again from the channel.
- **What forget-me can't remove:** the Wordle app's original messages stay in the
  Discord channel (they belong to the channel, not to wordbot), and wordbot's raw copy
  of those messages stays in its archive. To have your user ID removed from the raw copy
  too, ask as below.
- **A whole server's data:** a server admin can ask, and everything wordbot stores for
  that server, including the raw copy, is deleted.

To ask, or with any question about this policy, open an issue at
<https://github.com/adedeji-adeboyejo/wordBot/issues>. Don't include anything private in
the issue: say which server, and the developer will follow up.

## Children

Discord's own terms require users to be at least 13 (or older where local law says so).
wordbot stores nothing about anyone's age.

## Changes

If this policy changes, the new version is published here with a new date at the top.
The full history of changes is in this file's history on GitHub.
