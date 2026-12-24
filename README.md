# wordbot

Wordle stats for your Discord server. wordbot reads the daily group summaries the
[Wordle app](https://support-apps.discord.com/hc/en-us/articles/31598005086359-Wordle-FAQ)
posts in your Wordle channel and turns them into player cards, leaderboards and group
stats, with slash commands.

[Privacy policy](PRIVACY.md) · [Terms](TERMS.md)

## Getting started

Try it here: https://discord.com/oauth2/authorize?client_id=1577087484045697077&scope=bot+applications.commands&permissions=66560
 
1. Add wordbot to your server with its invite link. It only asks to view channels and read
   message history.
2. An admin (anyone with Manage Server) runs `/wordbot setup channel:#wordle`, picking the
   channel the Wordle app posts in, and the server's timezone if it isn't Toronto's.
3. wordbot imports the channel's history in the background, then reads new summaries
   every hour. Try `/wordbot leaderboard`, or `/wordbot help` for every command.

## Commands

| Command | What it shows | Who sees it |
| --- | --- | --- |
| `/wordbot stats [player]` | One player's all-time card: games, solve rate, average guesses, crowns (wins), streaks and guess distribution | Everyone in the channel |
| `/wordbot leaderboard [period]` | Players ranked by average guesses, for this week (default), this month or all time | Everyone in the channel |
| `/wordbot group [period]` | The channel's streak and its breaks, the crown leaderboard, and who plays most | Everyone in the channel |
| `/wordbot setup channel:#wordle [timezone]` | Registers the Wordle channel and imports its history (admins only) | Only you |
| `/wordbot forget-me` / `remember-me` | Deletes your results in this server and stops counting you / undoes it | Only you |
| `/wordbot help`, `/wordbot ping` | Every command; whether wordbot is up | Only you |

A fail counts as 7 guesses in averages. A crown is the day's fewest guesses.

```
Average leaderboard · this week

 #  Player        Avg guesses  Games  Solved
 1  John                  3.40      5    100%
 2  Kate                 3.75      4    100%
 2  Liam                 3.75      4     75%
 4  Sam                  4.33      3    100%

Not ranked yet: Cy (2 games), BolBol (1 game)
Mon 14 Dec to Sat 19 Dec 2026 · 3 games to rank · a fail counts as 7 guesses
```

## How it works

wordbot is serverless, on AWS, defined in Python with the AWS CDK (`infra/`).

```mermaid
flowchart LR
    discord([Discord])
    api[API Gateway<br/>HTTP API]
    interactions[Lambda<br/>interactions]
    worker[Lambda<br/>worker]
    schedule[EventBridge<br/>every hour]
    collector[Lambda<br/>collector]
    archive[(S3<br/>raw archive)]
    parser[Lambda<br/>parser]
    table[(DynamoDB<br/>wordbot)]
    alarm[CloudWatch alarm] --> email[SNS email]

    discord -- slash command --> api --> interactions
    interactions -- reads stats --> table
    interactions -- setup, forget-me,<br/>remember-me --> worker
    schedule --> collector
    collector -- new Wordle messages --> archive
    worker -- channel history --> archive
    archive -- new file --> parser --> table
    worker -- forget-me --> table
```

- **Commands** are answered by the interactions Lambda within Discord's 3 seconds: one
  DynamoDB query loads the server's history and the stats are worked out on the spot.
- **Collecting:** every hour the collector reads each registered channel from where it
  left off and saves the Wordle app's messages to S3, untouched. Each new file starts
  the parser, which turns a summary into one row for the day and one per player.
- **Setup and forget-me** take longer than 3 seconds, so the worker does them in the
  background and edits the command's reply when it's done.
- **The bot token** lives in SSM Parameter Store, readable only by the collector and
  the worker. It's never in the code, the repo or CloudFormation.
- **Errors** from any Lambda, or log lines marked as errors, set off one CloudWatch
  alarm that emails the developer.
- **Deploys** run from GitHub Actions on every merge to `main`, signing in to AWS
  through OIDC: there are no AWS keys anywhere.
