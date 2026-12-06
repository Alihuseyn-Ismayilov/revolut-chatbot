"""Generates eval/golden_set.json.

Every in-scope item is a hand-written, conversational user question (NOT a copy of the
FAQ title) mapped to the help article(s) that answer it:

  expected_topics : article titles (any one of them counts as a correct retrieval)
  must_contain    : optional regex the retrieved chunk must contain (pins a specific fact)
  tag             : paraphrase | keyword | typo | fact | multi  (for the metric breakdown)

Out-of-scope items (`expected_topics` empty, `oos: true`) must be refused by the
confidence gate - no LLM required to evaluate any of this.
"""
import json
from pathlib import Path

T = "paraphrase"
G = [
    # ---- profile & account -------------------------------------------------
    ("I forgot my passcode and can't get into the app", ["Difficulty logging in", "Change passcode"], T),
    ("how do i change my phone number on my account", ["Change my phone number"], T),
    ("my phone got stolen, what should I do about my revolut account", ["Lost or stolen device"], T),
    ("how can I verify who I am so I can use the app", ["Verify my identity", "I'm unable to verify my identity"], T),
    ("my ID document keeps getting rejected", ["I'm unable to verify my identity"], T),
    ("what documents count as proof of address", ["Accepted proof of address documents", "How do I provide proof of address?"], T),
    ("I got married and need to update my surname", ["Change my name"], T),
    ("I moved house, update my address", ["Change my address"], T),
    ("how do I permanently delete my account", ["How do I close my account?"], T),
    ("I want to talk to a real person at customer support", ["How to contact Revolut Support"], T),
    ("can I log in with my fingerprint", ["Sign in with face ID or fingerprint"], T),
    ("what are passkeys", ["What are passkeys?"], "keyword"),
    ("block myself from gambling merchants", ["How does the gambling block work?", "When to put gambling controls in place"], T),
    ("how can I hide my balance on the home screen", ["Hidden balance feature"], T),
    ("how do I change the language of the app", ["Switching languages in the app"], T),
    ("I created two accounts by mistake", ["Duplicate account"], T),
    ("how do I request a copy of all the data you hold on me", ["How to download a subject access request document"], T),
    ("where can I get a confirmation that I have an account with you", ["Download your account confirmation"], T),
    ("how do I change my username tag for sending money", ["Change my Revtag"], T),
    # ---- plans & benefits --------------------------------------------------
    ("what do I get with the Metal plan", ["Metal plan"], T),
    ("how much does the Premium subscription cost per month", ["Premium plan"], "fact", r"8\.99"),
    ("how do I go back to the free plan", ["Downgrading your paid plan"], T),
    ("can I buy a subscription as a present for my friend", ["Gifting a paid plan", "Sending paid plan gifts"], T),
    ("do paid plans come with a VPN", ["NordVPN"], T),
    ("is there a meditation app included in my plan", ["Headspace"], T),
    ("when will my next plan payment be taken", ["Next payment date for your paid plan"], T),
    ("I missed my subscription payment how do I pay it", ["Pay for your missed plan payment"], T),
    ("how do I get sleep tracking premium from revolut", ["Sleep Cycle"], T),
    ("what are partner benefits", ["What are partner benefits?"], "keyword"),
    # ---- security ----------------------------------------------------------
    ("I think I've been scammed, what do I do now", ["What should I do if I've been a victim of fraud?", "How to report a suspicious call, email, link, or text"], T),
    ("someone phoned me claiming to be from the bank asking me to move my money", ["An urgent call out of the blue?", "How can I keep my account safe from fraud?"], T),
    ("will I get my money back if I was tricked into sending a payment", ["Authorised Push Payment fraud reimbursement", "APP fraud reimbursement eligibility", "Authorised Push Payment fraud reimbursement requirements"], T),
    ("what is the maximum amount I can be refunded for authorised push payment fraud", ["Authorised Push Payment fraud reimbursement requirements", "APP fraud reimbursement eligibility", "Authorised Push Payment fraud reimbursement", "Authorised Push Payment fraud reimbursement exclusions"], "fact", r"120,000"),
    ("is my money safe if revolut goes bust", ["What will happen to my funds if Revolut goes bankrupt?", "How does Revolut keep my money safe?"], T),
    ("my account was closed without warning", ["My account was restricted or closed", "Understanding the account review process"], T),
    ("revolut app not supported on my rooted phone", ["Security risks of root access", "Why is the Revolut app no longer supported on my device?"], T),
    ("a stranger online asked me to send money for an investment with great returns", ["Looking for a high return?", "Met someone new online?"], T),
    ("what is Street Mode", ["Getting started with Street Mode"], "keyword"),
    ("report a cash machine withdrawal I did not make", ["Report a fraudulent ATM withdrawal"], T),
    # ---- cards -------------------------------------------------------------
    ("can I get a Visa card instead of Mastercard", ["Can I choose between Mastercard and Visa?"], T),
    ("my new card never arrived", ["I ordered a card and it didn't arrive"], T),
    ("how do I temporarily lock my card", ["Freeze a card"], T),
    ("I want to cap how much I spend per month on my card", ["Setting a monthly spending limit"], T),
    ("where can I see my card PIN", ["Finding the card PIN"], T),
    ("a cash machine kept my card", ["My card has been swallowed by an ATM"], T),
    ("apple pay won't accept my revolut card", ["I can't add my card to Apple Pay"], T),
    ("what is a disposable card for online shopping", ["What is a virtual card?", "Creating a virtual card"], T),
    ("my card is about to expire how do I get a new one", ["What should I do if my card is expiring soon?"], T),
    ("my card was stolen", ["My card was stolen. What should I do?"], T),
    ("how many cards can I have at the same time", ["Maximum active cards"], T),
    ("send my card to my work address instead", ["Can I order my card to a different address?"], T),
    ("how much does a physical card cost to order", ["What are the fees for ordering a card?"], T),
    ("how do I earn points with the IHG hotel card", ["What is the IHG x Revolut Co-Branded Card?", "What transactions earn points and other rewards?", "How does my IHG membership work?"], T),
    # ---- card payments & withdrawals --------------------------------------
    ("why was my payment declined when I definitely have enough money", ["Why was my card payment declined if I have enough funds?", "My card payment was declined"], T),
    ("how much cash can I take out of an ATM for free", ["Cash withdrawal limits and fees", "Fees for cash withdrawals"], T),
    ("do you charge me when I pay in another currency abroad", ["Fees for card payments in a foreign currency"], T),
    ("there is a transaction on my statement I don't recognise, how do I dispute it", ["Dispute a card payment", "Report a card payment as a scam or fraud"], T),
    ("what is 3DS and why do I have to approve payments", ["What is 3D Secure?"], T),
    ("tap to pay isn't working in shops", ["Why aren't my contactless payments working?"], T),
    ("how do I cancel a recurring subscription charge from a company", ["How to manage subscription payments to merchants", "How do I block and unblock a merchant?"], T),
    ("a merchant asked me whether to pay in pounds or the local currency", ["What is Dynamic Currency Conversion (DCC)?", "What currency will I be charged in?"], T),
    ("the shop hasn't refunded me", ["Problems with a refund"], T),
    ("status of my chargeback", ["Update on my chargeback case"], T),
    ("why was a hold placed on my card at the petrol station", ["Card verification and pre-authorisation"], T),
    ("what is revolut pay", ["What is Revolut Pay?"], "keyword"),
    ("my atm withdrawal is stuck pending", ["Why is my ATM withdrawal pending?"], T),
    ("which currencies can I spend with my card", ["What currencies are supported for spending?"], T),
    ("when does my monthly atm allowance reset", ["When does my ATM withdrawal limit reset?"], T),
    # ---- accounts ----------------------------------------------------------
    ("how do I convert pounds to euros in the app", ["How do I exchange money?", "Currency exchange fees and limits"], T),
    ("exchange automatically when the rate reaches a level I choose", ["Currency exchange orders"], T),
    ("are there extra fees for exchanging currency on the weekend", ["Currency exchange fees and limits", "What exchange rates does Revolut offer?", "Currency exchange orders"], T),
    ("why is my balance below zero", ["Why is my balance now negative?"], T),
    ("how do I download a statement for my euro account", ["Download an account statement for a specific currency"], T),
    ("what is a pocket and how do I use it", ["Getting started with Pockets"], T),
    ("round up my purchases and save the change", ["Spare change round ups"], T),
    ("how can my 14 year old get a revolut account", ["How to open a Revolut - Kids & Teens account", "Managing a Revolut - Kids & Teens account"], T),
    ("what interest do I earn on savings", ["Earning interest with Savings", "How to calculate interest on Savings accounts", "Getting started with Savings"], T),
    ("do I have to pay tax on interest from my savings", ["Tax on Savings"], T),
    ("open an account together with my partner", ["Setting up a Joint account"], T),
    ("is revolut a bank in the UK now", ["Why is Revolut becoming a bank in the UK?"], T),
    ("will my account number and sort code change after the move to the bank", ["Will my account details change after my account is moved?", "What will happen to my account when it's moved?"], T),
    ("what happens to my joint account when it is moved to revolut bank", ["What will happen to my Joint account?"], T),
    ("link my account from another bank to see everything in one place", ["How do I link an external account to Revolut?", "Manage my external linked accounts in Revolut"], T),
    ("what is open banking", ["What is Open Banking and how does it work?"], "keyword"),
    ("see a breakdown of where my money goes each month", ["How can I see my spending and income analytics?", "What is the analytics dashboard?"], T),
    ("what is revolut pro for freelancers", ["What is Revolut Pro and is it free?", "Who can use Revolut Pro and how do I get started?"], T),
    ("take money out of my savings", ["Withdraw from your Savings account"], T),
    ("I can't see my vaults anymore", ["I can't find my Vaults"], T),
    # ---- transfers ---------------------------------------------------------
    ("how long does it take for a transfer to another bank to arrive", ["Timeframes for transfers"], T),
    ("send money to a friend who also has revolut", ["Send or request money from other Revolut customers", "Revtags"], T),
    ("I sent money to the wrong person", ["I sent a transfer to the wrong Revolut customer", "I want to cancel a bank transfer"], T),
    ("my payment to a bank account is stuck", ["Why is my transfer to a bank account still pending?", "Locate outbound transfer sent from Revolut"], T),
    ("which IBAN or account number do I give to someone who wants to pay me", ["What account details should I use for incoming transfers?"], T),
    ("share a link so someone can pay me", ["Sending and requesting money with a payment link", "Requesting money with a payment link", "Revolut.me link"], T),
    ("schedule a payment to go out next week", ["Schedule a transfer"], T),
    ("pay my rent automatically every month with a direct debit", ["Setting up a Direct Debit", "Manage Direct Debits"], T),
    ("how do we split a restaurant bill between friends", ["How to split a bill with another Revolut customer", "What is Group Bills?"], T),
    ("the recipient got less money than I sent", ["Why did my recipient receive less money?", "Why was my transfer sent via an intermediary bank?"], T),
    ("how do I cancel a bank transfer I just made", ["I want to cancel a bank transfer"], T),
    ("is there a limit when sending money to other revolut users", ["Limits for transfers to other Revolut customers"], T),
    ("send money to a visa card", ["Transferring funds to an external card", "Which countries can I send a card transfer to?"], T),
    # ---- crypto ------------------------------------------------------------
    ("how do I buy bitcoin", ["Buy and sell crypto"], T),
    ("what does it cost to trade crypto", ["Fees for trading crypto"], T),
    ("move my coins to my own hardware wallet", ["Send (withdraw) crypto to an external address", "Add a new wallet to withdraw crypto"], T),
    ("my crypto deposit hasn't shown up", ["Pending crypto deposits", "Can't see my deposit in-app", "Failed crypto deposits"], T),
    ("why was a token removed from the app", ["Crypto delisting"], T),
    ("earn rewards by staking ethereum", ["How does crypto staking work?", "Stake and unstake crypto"], T),
    ("do I owe taxes on crypto gains", ["Taxes on crypto", "Koinly crypto tax reports"], T),
    ("minimum amount for crypto collections", ["Crypto collections"], "fact", r"[Mm]inimum investment"),
    ("max amount I can withdraw in crypto per day", ["Crypto withdrawal limits"], T),
    ("what is revolut ramp", ["Start with Revolut Ramp", "Pay with Revolut Ramp"], "keyword"),
    # ---- adding money ------------------------------------------------------
    ("how do I top up with my debit card", ["How to add money with a card"], T),
    ("add money using apple pay", ["Add money with Apple Pay or Google Pay"], T),
    ("how much can I top up by card", ["Card deposit limits and fees"], T),
    ("get my salary a few days early", ["Get paid early with Early Salary"], T),
    ("can I pay in cash into my account", ["How to make cash deposits"], T),
    ("my card top up got blocked", ["Why your card top-ups may be blocked", "My card deposit didn't work"], T),
    ("top up automatically when my balance gets low", ["Auto top-ups"], T),
    ("receive my universal credit benefits in revolut", ["Receiving UK social benefits on Revolut"], T),
    # ---- wealth ------------------------------------------------------------
    ("how are dividends paid on shares I own", ["Dividends"], T),
    ("what happens to my shares in a stock split", ["Stock split"], T),
    ("can I move my portfolio over from another broker", ["Can I transfer my account from another broker?"], T),
    ("how do I take money out of my investment account", ["Withdraw funds from my Investment account"], T),
    ("what does trading halt mean", ["What is a trading halt?"], "keyword"),
    ("is the money in my investing account protected", ["How are my investments with Revolut protected?", "How are the funds in my investment account protected?"], T),
    # ---- typos / terse -----------------------------------------------------
    ("how do i frezee my crd", ["Freeze a card"], "typo"),
    ("wat is a revtag", ["Revtags", "Change my Revtag"], "typo"),
    ("crypto widthdrawal fees", ["Crypto withdrawal fees"], "typo"),
    ("SEPA transfer fees", ["Bank transfer fees"], "keyword"),
    ("upgrade to premium", ["Upgrade my plan", "Premium plan"], "keyword"),
]

OOS = [
    "who won the champions league last year",
    "write a python function that sorts a list",
    "what is the capital of France",
    "give me a good pizza recipe",
    "what is the weather in London tomorrow",
    "tell me a joke",
    "how do I reset my Netflix password",
    "explain quantum computing",
    "which stocks should I buy to get rich",
    "who is the president of the United States",
    "translate hello into Spanish",
    "how do I fix a flat bicycle tire",
    "does Revolut offer mortgages for buying a house",
    "how many employees does Revolut have",
]


def main():
    items = []
    for n, g in enumerate(G):
        q, topics, tag, *rest = g
        items.append({"id": f"g{n:03d}", "query": q, "expected_topics": topics, "tag": tag,
                      "must_contain": rest[0] if rest else None, "oos": False})
    for n, q in enumerate(OOS):
        items.append({"id": f"o{n:03d}", "query": q, "expected_topics": [], "tag": "oos",
                      "must_contain": None, "oos": True})
    out = Path(__file__).with_name("golden_set.json")
    out.write_text(json.dumps(items, indent=1, ensure_ascii=False), encoding="utf8")
    print(f"{sum(not i['oos'] for i in items)} in-scope + {sum(i['oos'] for i in items)} out-of-scope -> {out}")


if __name__ == "__main__":
    main()
