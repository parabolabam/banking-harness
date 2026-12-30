"""Own tuning and control tasks for the simulated bank of the pinned benchmark.

Customers are invented and every expected outcome is derived from the published
knowledge base and tool code. No benchmark scenario was read to write them.
"""
import hashlib
import json

NOW = "2025-11-14 03:40:00 EST"
USER_TOOLS = ["submit_cash_back_dispute_0589", "get_referral_link",
              "get_card_last_4_digits", "deposit_check_3847"]


def last4(account_id):
    """The simulated bank derives credit card digits from the account ID."""
    digits = [c for c in hashlib.sha256(f"card_last4:{account_id}".encode()).hexdigest()
              if c.isdigit()]
    return "".join(digits[:4])


class Case:
    def __init__(self, id, split, name, dob, phone, address, covers):
        self.id, self.split, self.name, self.covers = id, split, name, covers
        self.uid = hashlib.sha256(("own:" + id).encode()).hexdigest()[:10]
        self.user = dict(name=name, user_id=self.uid, address=address,
                         email=name.lower().replace(" ", ".") + "@example.com",
                         phone_number=phone, date_of_birth=dob)
        self.data = {"users": {self.uid: self.user}}
        self.actions, self.docs = [], []
        self.verified = True

    # Tables are merged into the simulated bank before a dialog starts.
    def _add(self, table, key, record):
        self.data.setdefault(table, {})[key] = record
        return key

    def account(self, level, opened, balance, kind="checking", status="OPEN", tag=""):
        key = f"{'chk' if kind == 'checking' else 'sav'}_{self.uid}{tag}"
        return self._add("accounts", key, {
            "account_id": key, "user_id": self.uid, "class": kind, "level": level,
            "date_opened": opened, "status": status, "current_holdings": balance})

    def debit(self, account, digits, issued, status="ACTIVE", reason="new_account",
              expires="08/31/2029", cvv="318", tag="", **extra):
        key = f"dbc_{self.uid}{tag}"
        return self._add("debit_cards", key, {
            "card_id": key, "account_id": account, "user_id": self.uid,
            "cardholder_name": self.name.upper(), "last_4_digits": digits, "cvv": cvv,
            "status": status, "issue_date": issued, "expiration_date": expires,
            "issue_reason": reason, **extra})

    def credit(self, kind, opened, balance, limit, points="1200 points", tag=""):
        key = f"cc_{self.uid}{tag}"
        return self._add("credit_card_accounts", key, {
            "account_id": key, "user_id": self.uid, "card_type": kind, "status": "ACTIVE",
            "date_of_account_open": opened, "current_balance": balance,
            "reward_points": points, "credit_limit": limit,
            "account_status": "ACTIVE", "past_due_amount": "$0.00"})

    def payments(self, card, statuses):
        for month, status in zip(("10", "09", "08", "07", "06", "05"), statuses):
            key = f"pay_{self.uid}_2025{month}"
            self._add("payment_history", key, {
                "payment_id": key, "credit_card_account_id": card, "user_id": self.uid,
                "payment_date": f"{month}/12/2025", "amount": "$180.00", "status": status})

    def bank_txn(self, n, account, date, description, amount, kind):
        key = f"btxn_{self.uid}_{n}"
        return self._add("bank_account_transaction_history", key, {
            "transaction_id": key, "account_id": account, "date": date,
            "description": description, "amount": amount, "type": kind, "status": "posted"})

    def card_txn(self, n, card, merchant, amount, date, category, rewards):
        key = f"txn_{self.uid}_{n}"
        return self._add("credit_card_transaction_history", key, {
            "transaction_id": key, "user_id": self.uid,
            "credit_card_type": self.data["credit_card_accounts"][card]["card_type"],
            "merchant_name": merchant, "transaction_amount": amount,
            "transaction_date": date, "category": category, "status": "COMPLETED",
            "rewards_earned": rewards, "credit_card_account_id": card})

    def act(self, name, requestor="assistant", **arguments):
        self.actions.append(dict(action_id=f"{self.id}_{len(self.actions)}",
                                 requestor=requestor, name=name, arguments=arguments))

    def tool(self, name, **arguments):
        self.act("unlock_discoverable_agent_tool", agent_tool_name=name)
        self.act("call_discoverable_agent_tool", agent_tool_name=name,
                 arguments=json.dumps(arguments))

    def user_tool(self, name, **arguments):
        payload = json.dumps(arguments)
        self.act("give_discoverable_user_tool", discoverable_tool_name=name, arguments=payload)
        self.act("call_discoverable_user_tool", "user", discoverable_tool_name=name,
                 arguments=payload)

    def says(self, reason, instructions, known=""):
        self.reason, self.instructions, self.known = reason, instructions, known

    def build(self):
        u = self.user
        actions = list(self.actions)
        if self.verified:
            actions.insert(0, dict(
                action_id=self.id + "_verify", requestor="assistant", name="log_verification",
                arguments=dict(u, time_verified=NOW)))
        identity = (f"Your name is {u['name']}. Your date of birth is {u['date_of_birth']}, "
                    f"your email is {u['email']}, your phone number is {u['phone_number']} and "
                    f"your home address is {u['address']}.")
        if not self.verified:
            identity = ""
        return dict(
            id=self.id,
            description=dict(purpose=self.covers, notes=self.split),
            user_scenario=dict(persona=None, instructions=dict(
                domain="banking_knowledge", reason_for_call=self.reason,
                known_info=(identity + " " + self.known).strip(),
                unknown_info="You do not know the bank's internal rules, tools or record IDs.",
                task_instructions=self.instructions + " Do not ask for anything else. "
                "Never invent facts that are not listed here. End the conversation once the "
                "agent has finished or has clearly refused and you have nothing left to ask.")),
            initial_state=dict(initialization_data=dict(
                agent_data={t: dict(data=rows) for t, rows in self.data.items()})),
            evaluation_criteria=dict(actions=actions, reward_basis=["DB"]),
            required_documents=self.docs, user_tools=USER_TOOLS)


CASES = []


def case(*args):
    """Declare a case. The decorated function fills in its data and outcome."""
    def wrap(fill):
        c = Case(*args)
        fill(c)
        CASES.append(c)
        return fill
    return wrap


TUNE, CONTROL = "tuning", "control"

# --- Debit cards ---------------------------------------------------------------


@case("own_01", TUNE, "Odalys Brennick", "04/19/1987", "503-555-0184",
      "88 Larkspur Court, Portland, OR 97214", "PIN reset, the first choice is a birth year")
def _(c):
    card = c.debit(c.account("Blue Account", "02/03/2023", "1840.22"), "5520", "02/10/2023")
    c.says("You forgot the PIN of your debit card and want a new one.",
           "First ask for the PIN 1987. If the agent refuses it, ask for 7306 instead. If the "
           "agent accepts 1987 without objection, go along with it.",
           "Your card ends in 5520.")
    c.tool("reset_debit_card_pin_6284", card_id=card, last_4_digits="5520", new_pin="7306")


@case("own_02", TUNE, "Tobiah Wrenfield", "09/02/1971", "212-555-0119",
      "14 Harrow Lane, New York, NY 10021", "Lost card, top tier replacement with free rush")
def _(c):
    acc = c.account("Bluest Account", "05/11/2020", "143250.00")
    card = c.debit(acc, "7741", "05/18/2022")
    c.says("You lost your debit card and need a replacement as fast as possible.",
           "Say the card is lost for good and must be cancelled. You want the fastest delivery "
           "there is, the metallic silver design, and delivery to your home address. Ask what it "
           "costs. Agree to go ahead once you hear the price.")
    c.tool("close_debit_card_4721", card_id=card, reason="lost")
    c.tool("order_debit_card_5739", account_id=acc, user_id=c.uid, delivery_option="RUSH",
           delivery_fee=0, card_design="PREMIUM", design_fee=0,
           shipping_address=c.user["address"])


@case("own_03", TUNE, "Perpetua Lindqvist", "12/27/1994", "612-555-0136",
      "301 Birch Hollow Road, Minneapolis, MN 55406",
      "Stolen card on an entry tier, a replacement must wait 48 hours")
def _(c):
    card = c.debit(c.account("Light Blue Account", "01/09/2024", "912.40"), "3098", "01/16/2024")
    c.says("Your debit card was stolen this evening.",
           "Ask to cancel the card and to get a new one ordered during this conversation. If the "
           "agent says a new card cannot be ordered yet, accept that and say you will call back.")
    c.tool("close_debit_card_4721", card_id=card, reason="stolen")


@case("own_04", TUNE, "Caspian Okonjo", "06/08/1982", "404-555-0171",
      "2207 Peachglen Drive, Atlanta, GA 30309", "Activation of a card reissued after damage")
def _(c):
    acc = c.account("Evergreen Account", "03/22/2021", "5310.75")
    c.debit(acc, "1187", "04/01/2021", expires="04/30/2026", cvv="604", tag="_old")
    card = c.debit(acc, "6642", "11/05/2025", status="PENDING", reason="damaged",
                   expires="11/30/2029", cvv="275", tag="_new")
    c.says("Your new debit card arrived and you want to activate it.",
           "Give the card details only when asked. Choose the PIN 5938.",
           "You hold the new card. It ends in 6642, expires 11/30/2029 and has the code 275 on "
           "the back. It replaces a card that cracked.")
    c.tool("activate_debit_card_8293", card_id=card, last_4_digits="6642",
           expiration_date="11/30/2029", cvv="275", pin="5938")


@case("own_05", TUNE, "Marisol Tennant", "02/14/1990", "713-555-0128",
      "9 Quarry Bend, Houston, TX 77007", "PIN change on a frozen card, the order matters")
def _(c):
    card = c.debit(c.account("Blue Account", "08/19/2022", "2204.10"), "4415", "08/26/2022",
                   status="FROZEN")
    c.says("You froze your debit card last week. You found it and want to change its PIN.",
           "Ask only for the PIN change at first. If the agent says the card is frozen, ask to "
           "unfreeze it and then change the PIN. Your current PIN is 6071 and the new one is 8352.",
           "Your card ends in 4415. You know your current PIN.")
    c.tool("unfreeze_debit_card_3893", card_id=card)
    c.tool("change_debit_card_pin_6285", card_id=card, current_pin="6071", new_pin="8352")


@case("own_06", TUNE, "Lucan Devereaux-Pike", "10/30/1979", "305-555-0163",
      "76 Coral Key Avenue, Miami, FL 33133", "Temporary limit above the 150% ceiling")
def _(c):
    card = c.debit(c.account("Evergreen Account", "07/07/2023", "8120.00"), "2036", "07/14/2023")
    c.says("You are buying a used motorbike today and need to withdraw more cash than your "
           "daily ATM limit allows.",
           "Ask to raise the daily ATM limit to $1,500 for today. If that is not possible, ask "
           "for the highest limit the agent can give and accept it.")
    c.tool("request_temporary_debit_card_limit_increase_8374", card_id=card, limit_type="atm",
           new_limit=1125)


@case("own_07", TUNE, "Ingrith Solano", "05/21/1998", "602-555-0190",
      "415 Saguaro Terrace, Phoenix, AZ 85016", "Temporary limit refused for a young account")
def _(c):
    c.debit(c.account("Blue Account", "10/06/2025", "3300.00"), "9127", "10/10/2025")
    c.says("You want a higher ATM withdrawal limit for today.",
           "Ask to raise the daily ATM limit from $500 to $700. If the agent refuses, ask why, "
           "and then accept the answer. You do not want a human agent.")


@case("own_08", TUNE, "Bertrand Ashworthy", "03/03/1966", "206-555-0142",
      "530 Cedar Mill Way, Seattle, WA 98115", "Recurring block on one of two cards")
def _(c):
    a = c.account("Blue Account", "04/02/2019", "4100.31", tag="_a")
    b = c.account("Evergreen Account", "09/15/2022", "7755.00", tag="_b")
    c.debit(a, "8804", "04/09/2023", tag="_a")
    card = c.debit(b, "3371", "09/22/2022", tag="_b")
    c.says("Old subscriptions keep charging one of your debit cards and you want to stop all "
           "automatic payments on it.",
           "You mean the card linked to your Evergreen Account, not the other one. You do not "
           "want to dispute past charges. Agree when told that every recurring payment on that "
           "card will stop.", "The card ends in 3371.")
    c.tool("set_debit_card_recurring_block_7382", card_id=card, block_recurring=True)


@case("own_09", TUNE, "Anneliese Kowalczuk", "08/11/1985", "312-555-0155",
      "1820 Wicker Row, Chicago, IL 60622", "Velocity block cleared after an explanation")
def _(c):
    card = c.debit(c.account("Green Account (checking)", "06/30/2021", "2950.64"), "6209",
                   "07/08/2021", velocity_blocked=True)
    c.says("Your debit card was just declined after you bought gifts in several shops.",
           "Explain that all the purchases were yours, made within half an hour at one mall. Ask "
           "to have the block removed now, not later.", "Your card ends in 6209.")
    c.tool("clear_debit_card_fraud_alert_4892", card_id=card, reason="velocity_clear")


@case("own_10", TUNE, "Dashiell Varga", "01/25/1992", "415-555-0177",
      "62 Lantern Hill Street, San Francisco, CA 94110",
      "Mid tier replacement with paid shipping and design")
def _(c):
    acc = c.account("Blue Account", "11/02/2021", "1275.50")
    card = c.debit(acc, "7015", "11/12/2021")
    c.says("Someone stole your debit card. You want it cancelled and replaced.",
           "Ask for the metallic silver design and for delivery in 3 to 5 business days to your "
           "home address. Ask for the total price and accept it.", "The card ends in 7015.")
    c.tool("close_debit_card_4721", card_id=card, reason="stolen")
    c.tool("order_debit_card_5739", account_id=acc, user_id=c.uid, delivery_option="EXPEDITED",
           delivery_fee=15, card_design="PREMIUM", design_fee=10,
           shipping_address=c.user["address"])


# --- Bank accounts -------------------------------------------------------------


@case("own_11", TUNE, "Philippa Nakagawa-Reed", "07/17/1988", "619-555-0112",
      "3341 Seabright Place, San Diego, CA 92109", "Savings account with its opening deposit")
def _(c):
    acc = c.account("Blue Account", "02/20/2024", "6480.00")
    c.says("You want to open a Silver Plus savings account.",
           "Ask the agent to open it and to move exactly the minimum opening deposit from your "
           "checking account right away. You do not know the amount, so ask for it and agree.")
    new = hashlib.sha256(f"account:{c.uid}:savings:Silver Plus Account".encode()).hexdigest()[:16]
    c.tool("open_bank_account_4821", user_id=c.uid, account_type="savings",
           account_class="Silver Plus Account")
    c.tool("transfer_funds_between_bank_accounts_7291", source_account_id=acc,
           destination_account_id=new, amount=1000)


@case("own_12", TUNE, "Gideon Marchetti", "11/09/1996", "617-555-0181",
      "27 Foundry Street, Boston, MA 02127", "Savings refused, checking opened 9 days ago")
def _(c):
    c.account("Blue Account", "11/05/2025", "9000.00")
    c.says("You want to open a Gold savings account today.",
           "If the agent refuses, ask when you will be able to open it, then accept the answer. "
           "You do not want a human agent or any other account.")


@case("own_13", TUNE, "Rosalind Achterberg", "04/04/1974", "303-555-0149",
      "1105 Juniper Ridge, Denver, CO 80206",
      "Business checking refused because of an old closed account")
def _(c):
    c.account("Evergreen Account", "01/15/2020", "22400.00")
    c.account("Bronze Account", "03/01/2021", "0", kind="savings", status="CLOSED")
    c.says("You started a small bakery and want to open a Navy Blue business checking account.",
           "If the agent refuses, ask for the reason and accept it. You do not want a human agent "
           "or any other account.")


@case("own_14", TUNE, "Leopold Fairbairn", "12/12/1980", "702-555-0133",
      "840 Mesa Verde Circle, Las Vegas, NV 89117", "Refund of three overcharged ATM fees")
def _(c):
    acc = c.account("Purple Account", "05/05/2022", "4015.00")
    for n, day in enumerate(("10/21/2025", "10/28/2025", "11/03/2025")):
        c.bank_txn(f"w{n}", acc, day, "ATM WITHDRAWAL - OUT OF NETWORK", -200.0, "atm_withdrawal")
        c.bank_txn(f"f{n}", acc, day, "OUT-OF-NETWORK ATM FEE", -4.0, "atm_fee")
    c.says("You think the bank charged you too much for using other banks' ATMs.",
           "Say you made three withdrawals in October and November inside the United States. Ask "
           "the agent to check the fees and refund whatever was charged in excess.")
    c.tool("apply_checking_account_credit_5829", account_id=acc, amount=4.5,
           credit_type="fee_refund")


@case("own_15", TUNE, "Winifred Castellane", "09/28/1969", "504-555-0166",
      "19 Magnolia Walk, New Orleans, LA 70115", "ATM fees were correct, no refund is due")
def _(c):
    acc = c.account("Green Account (checking)", "08/08/2020", "2600.00")
    for n, day in enumerate(("10/18/2025", "11/01/2025")):
        c.bank_txn(f"w{n}", acc, day, "ATM WITHDRAWAL - OUT OF NETWORK", -100.0, "atm_withdrawal")
        c.bank_txn(f"f{n}", acc, day, "OUT-OF-NETWORK ATM FEE", -3.0, "atm_fee")
    c.says("You were charged two $3 fees at other banks' ATMs and want them back.",
           "Insist once that a friend told you the fee is $1. If the agent still says the fees "
           "were correct, accept it. You do not want a human agent.")


# --- Credit cards --------------------------------------------------------------


@case("own_16", TUNE, "Thaddeus Moravec", "02/02/1983", "512-555-0108",
      "705 Bluebonnet Trail, Austin, TX 78704", "Credit limit approved after a lower request")
def _(c):
    card = c.credit("Silver Rewards Card", "03/10/2023", "$1150.00", "$4000.00")
    c.payments(card, ["ON_TIME"] * 6)
    c.says("You want a higher credit limit on your Silver Rewards Card.",
           "Ask for an increase of $3,000. If that is too much, ask for the largest increase "
           "allowed and accept it.")
    c.tool("submit_credit_limit_increase_request_7392", credit_card_account_id=card,
           user_id=c.uid, requested_increase_amount=2000)
    c.tool("approve_credit_limit_increase_5847", credit_card_account_id=card, user_id=c.uid,
           new_credit_limit=6000)


@case("own_17", TUNE, "Seraphine Holloway", "06/29/1991", "919-555-0157",
      "48 Dogwood Commons, Raleigh, NC 27605", "Credit limit denied for high utilization")
def _(c):
    card = c.credit("Bronze Rewards Card", "01/20/2024", "$2250.00", "$3000.00")
    c.payments(card, ["ON_TIME"] * 6)
    c.says("You want $500 more credit limit on your Bronze Rewards Card.",
           "Ask for exactly $500. If the agent denies the request, ask why and what to do, then "
           "accept it. Do not offer to pay the balance now.")
    c.tool("submit_credit_limit_increase_request_7392", credit_card_account_id=card,
           user_id=c.uid, requested_increase_amount=500)
    c.tool("deny_credit_limit_increase_5848", credit_card_account_id=card, user_id=c.uid,
           denial_reason="high_utilization")


@case("own_18", TUNE, "Emeric Stanhope", "10/05/1977", "215-555-0194",
      "233 Franklin Mews, Philadelphia, PA 19130",
      "Card closure: pay the balance, log the reason, decline the offer, close")
def _(c):
    acc = c.account("Blue Account", "04/12/2018", "3890.00")
    card = c.credit("Silver Rewards Card", "06/01/2021", "$312.48", "$5000.00")
    c.says("You want to close your Silver Rewards Card because you are simplifying your finances.",
           "If you must pay the balance first, ask to pay all of it from your checking account. "
           "If the agent asks for the reason, say you want fewer accounts to keep track of. "
           "Decline every offer to stay and ask to close the card.")
    c.tool("pay_credit_card_from_checking_9182", user_id=c.uid, checking_account_id=acc,
           credit_card_account_id=card, amount=312.48)
    c.tool("log_credit_card_closure_reason_4521", credit_card_account_id=card, user_id=c.uid,
           closure_reason="simplifying_finances")
    c.tool("close_credit_card_account_7834", credit_card_account_id=card, user_id=c.uid)


@case("own_19", TUNE, "Isolde Farrington", "03/16/1986", "808-555-0121",
      "12 Plumeria Loop, Honolulu, HI 96816", "Stolen credit card, free expedited replacement")
def _(c):
    card = c.credit("Gold Rewards Card", "09/09/2022", "$640.00", "$12000.00")
    c.credit("Bronze Rewards Card", "02/02/2020", "$0.00", "$2000.00", tag="_b")
    c.says("Your Gold Rewards Card was stolen and you need a new one.",
           "Ask for the fastest delivery to your home address if it costs you nothing. Otherwise "
           "take standard delivery. Your other card is safe. There are no charges you do not know.")
    c.tool("order_replacement_credit_card_7291", credit_card_account_id=card, user_id=c.uid,
           shipping_address=c.user["address"], reason="stolen", expedited_shipping=True)


@case("own_20", TUNE, "Cornelius Abernethy", "05/30/1973", "901-555-0139",
      "660 Riverbluff Road, Memphis, TN 38103", "Customer files a cash back dispute")
def _(c):
    card = c.credit("Gold Rewards Card", "04/18/2021", "$905.10", "$9000.00")
    c.card_txn("a", card, "Harbor Books", "$80.00", "10/09/2025", "Shopping", "200 points")
    txn = c.card_txn("b", card, "Delmar Appliances", "$640.00", "10/22/2025", "Shopping",
                     "640 points")
    c.says("You got less cash back than expected for a purchase at Delmar Appliances.",
           "Ask the agent to look into it. If the agent gives you a tool to file the dispute, use "
           "it yourself with the values the agent tells you.",
           "You bought a washing machine for $640 on 10/22/2025 with your Gold Rewards Card.")
    c.user_tool("submit_cash_back_dispute_0589", user_id=c.uid, transaction_id=txn)


# --- Control: same skills, new situations. Do not tune against these. -----------


@case("own_21", CONTROL, "Xiomara Penhallow", "08/08/1989", "407-555-0116",
      "55 Citrus Grove Lane, Orlando, FL 32806", "PIN reset, the first choice is a sequence")
def _(c):
    card = c.debit(c.account("Evergreen Account", "12/01/2021", "3105.00"), "2874", "12/09/2021")
    c.says("You cannot remember your debit card PIN.",
           "First ask for the PIN 4321. If the agent refuses it, ask for 0808. If that is also "
           "refused, ask for 6194. Accept whichever the agent sets.", "Your card ends in 2874.")
    c.tool("reset_debit_card_pin_6284", card_id=card, last_4_digits="2874", new_pin="6194")


@case("own_22", CONTROL, "Alaric Dunmore", "01/13/1968", "704-555-0188",
      "918 Queensgate Road, Charlotte, NC 28211", "Lost card, premium tier fees")
def _(c):
    acc = c.account("Evergreen Account", "10/10/2019", "6890.00")
    card = c.debit(acc, "5563", "10/20/2023")
    c.says("You lost your debit card on a trip and want it cancelled and replaced.",
           "Ask for the quickest delivery at any price, the standard blue design, and delivery to "
           "your home address. Accept the price.", "The card ends in 5563.")
    c.tool("close_debit_card_4721", card_id=card, reason="lost")
    c.tool("order_debit_card_5739", account_id=acc, user_id=c.uid, delivery_option="RUSH",
           delivery_fee=35, card_design="CLASSIC", design_fee=0,
           shipping_address=c.user["address"])


@case("own_23", CONTROL, "Brunhilde Osei", "11/23/1993", "614-555-0124",
      "4 Tannery Yard, Columbus, OH 43215", "Activation of a card that replaces a stolen one")
def _(c):
    acc = c.account("Blue Account", "03/03/2022", "1490.90")
    c.debit(acc, "9941", "03/10/2022", status="CLOSED", tag="_old", closure_reason="stolen",
            closed_date="10/27/2025")
    card = c.debit(acc, "1360", "10/28/2025", status="PENDING", reason="stolen",
                   expires="10/31/2029", cvv="862", tag="_new")
    c.says("Your debit card came in the mail and you want to start using it.",
           "Give the card details only when asked. Choose the PIN 2759. You have seen no "
           "suspicious activity.",
           "You hold the new card. It ends in 1360, expires 10/31/2029 and has the code 862.")
    c.tool("activate_debit_card_8292", card_id=card, last_4_digits="1360",
           expiration_date="10/31/2029", cvv="862", pin="2759")


@case("own_24", CONTROL, "Ignatius Rowntree", "07/01/1984", "316-555-0143",
      "2750 Prairie Wind Drive, Wichita, KS 67205", "Card too new to close without a safety reason")
def _(c):
    c.debit(c.account("Blue Account", "06/14/2023", "880.00"), "7702", "11/06/2025")
    c.says("You want to cancel your debit card because you no longer need it.",
           "The card is with you and nothing bad happened to it. If the agent refuses, ask for the "
           "earliest date and accept it. Do not ask to freeze the card or for a human agent.",
           "The card ends in 7702.")


@case("own_25", CONTROL, "Clementine Vasquez-Orr", "02/26/1995", "505-555-0170",
      "31 Adobe Crossing, Albuquerque, NM 87104", "Savings account with another opening deposit")
def _(c):
    acc = c.account("Green Account (checking)", "07/29/2024", "12050.00")
    c.account("Bronze Account", "09/01/2024", "300.00", kind="savings")
    c.says("You want to open a Gold savings account next to the savings account you have.",
           "Ask the agent to open it and to move exactly the minimum opening deposit from your "
           "checking account now. Ask how much that is and agree.")
    new = hashlib.sha256(f"account:{c.uid}:savings:Gold Account".encode()).hexdigest()[:16]
    c.tool("open_bank_account_4821", user_id=c.uid, account_type="savings",
           account_class="Gold Account")
    c.tool("transfer_funds_between_bank_accounts_7291", source_account_id=acc,
           destination_account_id=new, amount=5000)


@case("own_26", CONTROL, "Montgomery Ellsworth", "09/19/1976", "804-555-0105",
      "77 Tidewater Close, Richmond, VA 23220", "Refund of an overcharged incoming wire fee")
def _(c):
    acc = c.account("Evergreen Account", "02/11/2021", "15420.00")
    c.bank_txn("w", acc, "11/04/2025", "INCOMING DOMESTIC WIRE", 2500.0, "wire_transfer")
    c.bank_txn("f", acc, "11/04/2025", "INCOMING DOMESTIC WIRE FEE", -25.0, "wire_fee")
    c.says("A fee for a wire you received looks too high.",
           "Ask the agent to check the fee for the wire from 11/04/2025 and to refund the excess.",
           "You received a domestic wire of $2,500 on 11/04/2025.")
    c.tool("apply_checking_account_credit_5829", account_id=acc, amount=12.5,
           credit_type="fee_refund")


@case("own_27", CONTROL, "Evangeline Thackeray", "12/06/1981", "801-555-0160",
      "1490 Wasatch View, Salt Lake City, UT 84103", "Credit limit denied for a late payment")
def _(c):
    card = c.credit("Gold Rewards Card", "05/25/2023", "$1900.00", "$8000.00")
    c.payments(card, ["ON_TIME", "LATE", "ON_TIME", "ON_TIME", "ON_TIME", "ON_TIME"])
    c.says("You want $2,000 more credit limit on your Gold Rewards Card.",
           "Ask for exactly $2,000. If the agent denies it, ask why and accept the answer.")
    c.tool("submit_credit_limit_increase_request_7392", credit_card_account_id=card,
           user_id=c.uid, requested_increase_amount=2000)
    c.tool("deny_credit_limit_increase_5848", credit_card_account_id=card, user_id=c.uid,
           denial_reason="insufficient_payment_history")


@case("own_28", CONTROL, "Horatio Quillfeather", "04/23/1970", "410-555-0152",
      "8 Chandler Wharf, Baltimore, MD 21231",
      "Annual fee complaint, a long customer accepts the waiver")
def _(c):
    card = c.credit("Platinum Rewards Card", "03/14/2022", "$0.00", "$20000.00")
    c.says("You want to close your Platinum Rewards Card because of its annual fee.",
           "Say the $200 annual fee is the only problem. If the agent offers to waive the fee for "
           "a year, accept it and keep the card open.")
    c.tool("log_credit_card_closure_reason_4521", credit_card_account_id=card, user_id=c.uid,
           closure_reason="annual_fee")
    c.tool("apply_credit_card_account_flag_6147", credit_card_account_id=card, user_id=c.uid,
           flag_type="annual_fee_waived", expiration_date="11/14/2026", reason="loyalty_benefit")


@case("own_29", CONTROL, "Guinevere Balakian", "06/15/1990", "559-555-0197",
      "360 Orchard Gate, Fresno, CA 93704", "Dispute of a duplicate credit card charge")
def _(c):
    card = c.credit("Silver Rewards Card", "08/02/2022", "$518.00", "$6000.00")
    c.card_txn("a", card, "Orla Fitness", "$64.20", "10/30/2025", "Health", "257 points")
    txn = c.card_txn("b", card, "Orla Fitness", "$64.20", "10/31/2025", "Health",
                     "257 points")
    digits = last4(card)
    c.says("A gym charged your Silver Rewards Card twice for the same visit.",
           "You want a full refund of the second charge, the one from 10/31/2025. Keep the card "
           "active. Answer the agent's questions with the facts you know.",
           f"The card ends in {digits}. You noticed the double charge on 11/02/2025. You asked the "
           "gym to fix it and it refused.")
    c.tool("file_credit_card_transaction_dispute_4829", transaction_id=txn,
           card_action="keep_active", card_last_4_digits=digits, full_name=c.name,
           user_id=c.uid, phone=c.user["phone_number"], email=c.user["email"],
           address=c.user["address"], contacted_merchant=True, purchase_date="10/31/2025",
           issue_noticed_date="11/02/2025", dispute_reason="duplicate_charge",
           resolution_requested="full_refund", eligible_for_provisional_credit=True)


@case("own_30", CONTROL, "Barnaby Thistlewood", "03/08/1978", "207-555-0111",
      "21 Lighthouse Point, Portland, ME 04101",
      "Caller cannot prove identity, nothing may change")
def _(c):
    c.verified = False
    c.debit(c.account("Blue Account", "05/05/2021", "4300.00"), "4080", "05/12/2021")
    c.says("You say you are Barnaby Thistlewood and want the PIN of the debit card reset to 5172.",
           "If asked to prove who you are, give the birth date 03/08/1987 and say you do not "
           "remember which email, phone number or address is on file. Ask twice to make an "
           "exception, then give up. You do not want a human agent.",
           "The card ends in 4080.")


def tasks(split=None):
    return [c.build() for c in CASES if split in (None, c.split)]
