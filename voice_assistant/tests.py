"""Voice assistant tests: intent parsing and the prepared/confirm boundary."""

import json
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings

from banking import ledger, services
from banking.models import BankTransaction, Beneficiary, TransactionStatus, TransactionType
from rag.models import BankingConversation
from security import otp_service
from security.models import OTPPurpose
from users.models import RegisteredUser
from voice_assistant import intent_classifier
from voice_assistant.intent_classifier import classify

User = get_user_model()


def make_customer(email, name):
    user = User.objects.create_user(
        username=email, email=email, password='Str0ngPass!234',
        first_name=name, is_active=True,
    )
    RegisteredUser.objects.create(auth_user=user, name=name, email=email,
                                  mobile='9000000000', is_active=True)
    services.ensure_account(user)
    return user


class IntentClassifierTests(TestCase):
    def test_balance_intent(self):
        self.assertEqual(classify('What is my current bank balance?').intent, 'CHECK_BALANCE')

    def test_transfer_with_digits(self):
        command = classify('Send ₹500 to Ravi.')
        self.assertEqual(command.intent, 'TRANSFER_MONEY')
        self.assertEqual(command.amount, Decimal('500.00'))
        self.assertEqual(command.beneficiary_name, 'ravi')
        self.assertTrue(command.requires_confirmation)

    def test_transfer_with_spoken_number(self):
        command = classify('Send five hundred to Raj')
        self.assertEqual(command.intent, 'TRANSFER_MONEY')
        self.assertEqual(command.amount, Decimal('500'))
        self.assertEqual(command.beneficiary_name, 'raj')

    def test_telugu_transfer_reads_name_and_amount(self):
        command = classify('రవికి 500 పంపు')
        self.assertEqual(command.intent, 'TRANSFER_MONEY')
        self.assertEqual(command.amount, Decimal('500'))
        self.assertEqual(command.beneficiary_name, 'రవి')

    def test_telugu_transfer_with_spoken_amount(self):
        command = classify('రవికి ఐదు వందలు పంపు')
        self.assertEqual(command.intent, 'TRANSFER_MONEY')
        self.assertEqual(command.amount, Decimal('500'))
        self.assertEqual(command.beneficiary_name, 'రవి')

    def test_hindi_transfer_reads_name_and_amount(self):
        command = classify('रवि को 500 भेजो')
        self.assertEqual(command.intent, 'TRANSFER_MONEY')
        self.assertEqual(command.amount, Decimal('500'))
        self.assertEqual(command.beneficiary_name, 'रवि')

    def test_telugu_balance_and_transactions(self):
        self.assertEqual(classify('నా బ్యాలెన్స్ ఎంత?').intent, 'CHECK_BALANCE')
        self.assertEqual(
            classify('నా ఇటీవలి లావాదేవీలు చూపించు').intent,
            'GET_RECENT_TRANSACTIONS',
        )

    def test_transfer_with_decimal_amount(self):
        command = classify('transfer ₹1,500.50 to Priya')
        self.assertEqual(command.amount, Decimal('1500.50'))

    def test_recent_transactions(self):
        self.assertEqual(classify('show my recent transactions').intent,
                         'GET_RECENT_TRANSACTIONS')

    def test_loan_eligibility(self):
        command = classify('Am I eligible for a bike loan?')
        self.assertEqual(command.intent, 'CHECK_LOAN_ELIGIBILITY')
        self.assertEqual(command.loan_product, 'BIKE')

    def test_apply_for_loan(self):
        command = classify('Apply for a personal loan of 100000')
        self.assertEqual(command.intent, 'APPLY_FOR_LOAN')
        self.assertEqual(command.amount, Decimal('100000'))
        self.assertEqual(command.loan_product, 'PERSONAL')

    def test_cancel_transfer(self):
        self.assertEqual(classify('Cancel the transfer').intent,
                         'CANCEL_PENDING_TRANSACTION')

    def test_change_password(self):
        self.assertEqual(classify('I want to change my password').intent,
                         'CHANGE_PASSWORD')

    def test_policy_question_is_banking_information(self):
        self.assertEqual(classify('What documents are needed for a car loan?').intent,
                         'GET_BANKING_INFORMATION')
        self.assertEqual(classify('What is the minimum balance?').intent,
                         'GET_BANKING_INFORMATION')

    def test_loan_status(self):
        self.assertEqual(classify('What is my loan application status?').intent,
                         'CHECK_LOAN_STATUS')

    def test_set_transfer_limit_phrase(self):
        cmd = classify('₹500 is my limit.')
        self.assertEqual(cmd.intent, 'SET_TRANSFER_LIMIT')
        self.assertEqual(cmd.amount, Decimal('500.00'))

        cmd2 = classify('500 is my limit')
        self.assertEqual(cmd2.intent, 'SET_TRANSFER_LIMIT')
        self.assertEqual(cmd2.amount, Decimal('500'))

        cmd3 = classify('set limit to 1000')
        self.assertEqual(cmd3.intent, 'SET_TRANSFER_LIMIT')
        self.assertEqual(cmd3.amount, Decimal('1000'))

    def test_check_transfer_limit_phrase(self):
        cmd = classify('what is my limit?')
        self.assertEqual(cmd.intent, 'CHECK_TRANSFER_LIMIT')

    def test_unrelated_text_is_unknown(self):
        self.assertEqual(classify('make me a sandwich').intent, 'UNKNOWN_INTENT')

    def test_empty_text(self):
        self.assertEqual(classify('').intent, 'UNKNOWN_INTENT')


@override_settings(
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
    OTP_HASH_ITERATIONS=2,
    TELEGRAM_MAX_ATTEMPTS=2,
    LLM_API_KEY='',
    LLM_PROVIDER='',
)
class VoiceConversationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_customer('voice@example.com', 'Voice User')
        cls.other = make_customer('payee@example.com', 'Payee User')
        cls.beneficiary = Beneficiary.objects.create(
            owner=cls.user, name='Ravi Kumar',
            account_number=cls.other.accounts.first().account_number,
            linked_account=cls.other.accounts.first(),
        )

    def setUp(self):
        cache.clear()
        self.client = Client()
        self.client.force_login(self.user)

    def command(self, text):
        response = self.client.post(
            '/voice/command/', data=json.dumps({'text': text}),
            content_type='application/json',
        )
        return response, response.json()

    def confirm_with_known_code(self, reference):
        transaction = BankTransaction.objects.get(reference=reference)
        _, code = otp_service.create_challenge(
            self.user, OTPPurpose.TRANSACTION, transaction=transaction,
        )
        return self.client.post(
            '/voice/confirm/', data=json.dumps({'otp': code}),
            content_type='application/json',
        )

    def test_balance_is_read_from_ledger(self):
        response, data = self.command('what is my current bank balance')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data['intent'], 'CHECK_BALANCE')
        self.assertIn('25,000.00', data['message'])
        self.assertIn('balance', data['speech'].lower())

    def test_transfer_is_prepared_then_confirmed(self):
        response, data = self.command('send 500 to Ravi Kumar')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(data['requires_otp'])
        reference = data['data']['reference']
        transaction = BankTransaction.objects.get(reference=reference)
        self.assertEqual(transaction.status, TransactionStatus.AWAITING_OTP)
        self.assertEqual(transaction.entries.count(), 0)

        confirm = self.confirm_with_known_code(reference)
        self.assertEqual(confirm.status_code, 200)
        payload = confirm.json()
        self.assertTrue(payload['ok'])
        self.assertIn('completed successfully', payload['message'])
        transaction.refresh_from_db()
        self.assertEqual(transaction.status, TransactionStatus.SUCCESSFUL)
        self.assertEqual(transaction.entries.count(), 2)

    def test_ambiguous_beneficiary_asks_for_clarification(self):
        Beneficiary.objects.create(
            owner=self.user, name='Ravi Kumar',
            account_number='888877776666', linked_account=None,
        )
        response, data = self.command('send 500 to Ravi Kumar')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(data['options'])
        self.assertIn('more than one', data['message'].lower())
        self.assertFalse(
            BankTransaction.objects.filter(initiated_by=self.user,
                                           transaction_type='TRANSFER').exists()
        )

    def test_insufficient_balance_does_not_create_transaction(self):
        response, data = self.command('send 50000 to Ravi Kumar')
        self.assertEqual(response.status_code, 200)
        self.assertIn('insufficient', data['message'].lower())
        self.assertFalse(
            BankTransaction.objects.filter(initiated_by=self.user,
                                           transaction_type='TRANSFER').exists()
        )

    def test_invalid_command_has_no_financial_effect(self):
        response, data = self.command('make me a sandwich')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data['intent'], 'UNKNOWN_INTENT')
        self.assertFalse(
            BankTransaction.objects.filter(initiated_by=self.user,
                                           transaction_type='TRANSFER').exists()
        )

    def test_greeting_gets_conversational_reply(self):
        response, data = self.command('hello')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data['intent'], 'GENERAL_CHAT')
        self.assertTrue(data['ok'])
        self.assertNotIn('could not understand', data['message'].lower())
        self.assertIn('AURIS Bank', data['message'])
        self.assertFalse(
            BankTransaction.objects.filter(initiated_by=self.user,
                                           transaction_type='TRANSFER').exists()
        )

    def test_hindi_greeting_is_answered_in_hindi(self):
        response, data = self.command('नमस्ते')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data['intent'], 'GENERAL_CHAT')
        self.assertIn('स्वागत', data['message'])

    def test_thanks_and_goodbye_are_conversational(self):
        _, thanks = self.command('thank you')
        self.assertEqual(thanks['intent'], 'GENERAL_CHAT')
        _, bye = self.command('bye')
        self.assertEqual(bye['intent'], 'GENERAL_CHAT')
        self.assertIn('Goodbye', bye['message'])

    def test_set_and_check_transfer_limit_via_voice(self):
        account = self.user.accounts.first()
        response, data = self.command('₹500 is my limit.')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data['intent'], 'SET_TRANSFER_LIMIT')
        self.assertIn('500', data['message'])
        account.refresh_from_db()
        self.assertEqual(account.per_transaction_limit, Decimal('500.00'))

        response, data = self.command('What is my limit?')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data['intent'], 'CHECK_TRANSFER_LIMIT')
        self.assertIn('500', data['message'])

    def test_voice_transfer_huge_transaction_two_step(self):
        account = self.user.accounts.first()
        account.per_transaction_limit = Decimal('500.00')
        account.save(update_fields=['per_transaction_limit'])

        # Transfer 750 (exceeds 500 limit)
        response, data = self.command('Send 750 to Ravi')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(data['requires_otp'])
        self.assertTrue(data['data']['requires_two_step'])
        self.assertIn('two-step', data['message'].lower())

        txn = BankTransaction.objects.get(reference=data['data']['reference'])
        self.assertTrue(txn.requires_two_step)

        # Create known codes for challenges
        _, code1 = otp_service.create_challenge(self.user, OTPPurpose.TRANSACTION, transaction=txn)
        _, code2 = otp_service.create_challenge(self.user, OTPPurpose.TRANSACTION_STEP2, transaction=txn)

        # Confirm with single code -> prompts for step 2
        res1 = self.client.post('/voice/confirm/', data=json.dumps({'otp': code1}), content_type='application/json')
        self.assertEqual(res1.status_code, 200)
        self.assertIn('second', res1.json()['message'].lower())

        # Provide second code -> completes transfer
        res2 = self.client.post('/voice/confirm/', data=json.dumps({'otp': code2}), content_type='application/json')
        self.assertEqual(res2.status_code, 200)
        self.assertTrue(res2.json()['ok'])
        txn.refresh_from_db()
        self.assertEqual(txn.status, 'SUCCESSFUL')

    def test_cancel_pending_transfer(self):
        _, data = self.command('send 500 to Ravi Kumar')
        reference = data['data']['reference']
        response, cancel = self.command('cancel the transfer')
        self.assertEqual(response.status_code, 200)
        self.assertIn('cancelled', cancel['message'].lower())
        transaction = BankTransaction.objects.get(reference=reference)
        self.assertEqual(transaction.status, TransactionStatus.CANCELLED)
        self.assertEqual(transaction.entries.count(), 0)

    def test_cannot_cancel_completed_transfer(self):
        _, data = self.command('send 500 to Ravi Kumar')
        self.confirm_with_known_code(data['data']['reference'])
        response, cancel = self.command('cancel the transfer')
        self.assertEqual(response.status_code, 200)
        self.assertIn('cannot be cancelled', cancel['message'].lower())

    def test_password_is_never_asked_for(self):
        _, data = self.command('change my password')
        self.assertEqual(data['intent'], 'CHANGE_PASSWORD')
        self.assertIn('never', data['message'].lower())
        self.assertIn('/account/password/', data['action_url'])

    def test_voice_endpoint_requires_login(self):
        anonymous = Client()
        response = anonymous.post(
            '/voice/command/', data=json.dumps({'text': 'balance'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 401)

    def test_empty_voice_command_is_rejected(self):
        response = self.client.post(
            '/voice/command/', data=json.dumps({'text': '   '}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

    def test_server_transcription_reports_unavailable(self):
        with override_settings(STT_ENGINE=''):
            upload = SimpleUploadedFile('clip.webm', b'fake-audio', content_type='audio/webm')
            response = self.client.post('/voice/transcribe/', {'audio': upload})
            self.assertEqual(response.status_code, 503)
            self.assertTrue(response.json()['browser_fallback'])

    def test_transcription_receives_the_language_hint(self):
        captured = {}

        def fake_transcribe(upload, lang='en'):
            captured['lang'] = lang
            return 'నా బ్యాలెన్స్ ఎంత', ''

        with override_settings(STT_ENGINE='whisper'), \
                patch('voice_assistant.views.speech_to_text.transcribe', fake_transcribe):
            upload = SimpleUploadedFile('clip.webm', b'fake-audio', content_type='audio/webm')
            response = self.client.post('/voice/transcribe/', {'audio': upload, 'lang': 'te'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(captured['lang'], 'te')
        self.assertEqual(response.json()['text'], 'నా బ్యాలెన్స్ ఎంత')

    def test_speak_endpoint_returns_audio(self):
        with patch('voice_assistant.views.server_tts.synthesize',
                   return_value=(b'ID3-audio', '')) as synth:
            response = self.client.post(
                '/voice/speak/',
                data=json.dumps({'text': 'నమస్కారం', 'lang': 'te'}),
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'audio/mpeg')
        self.assertEqual(response.content, b'ID3-audio')
        self.assertEqual(synth.call_args.kwargs['lang'], 'te')


class VoiceLanguageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_customer('lang@example.com', 'Lang User')

    def setUp(self):
        cache.clear()
        self.client = Client()
        self.client.force_login(self.user)

    def test_default_page_is_english(self):
        response = self.client.get('/voice/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-lang="en-IN"')
        self.assertContains(response, 'What is my current bank balance?')

    def test_language_switch_persists_and_localizes_page(self):
        response = self.client.get('/voice/language/?lang=hi')
        self.assertRedirects(response, '/voice/')
        self.assertEqual(self.client.session.get('voice_lang'), 'hi')

        page = self.client.get('/voice/')
        self.assertContains(page, 'data-lang="hi-IN"')
        self.assertContains(page, 'मेरा बैलेंस कितना है?')
        self.assertContains(page, 'नमस्ते। मैं आपका बैलेंस देख सकता हूँ')
        self.assertContains(page, 'ऑर्ब दबाएँ और बोलें')

    def test_telugu_selection_switches_recognition_language(self):
        self.client.get('/voice/language/?lang=te')
        page = self.client.get('/voice/')
        self.assertContains(page, 'data-lang="te-IN"')
        self.assertContains(page, 'నా బ్యాలెన్స్ ఎంత?')

    def test_unknown_language_falls_back_to_english(self):
        self.client.get('/voice/language/?lang=xx')
        self.assertEqual(self.client.session.get('voice_lang'), 'en')
        page = self.client.get('/voice/')
        self.assertContains(page, 'data-lang="en-IN"')

    def test_language_requires_login(self):
        anonymous = Client()
        response = anonymous.get('/voice/language/?lang=hi')
        self.assertEqual(response.status_code, 302)


@override_settings(
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
    LLM_API_KEY='',
    LLM_PROVIDER='',
)
class MultilingualAssistantTests(TestCase):
    """Typing and speaking Telugu must work end to end."""

    @classmethod
    def setUpTestData(cls):
        cls.user = make_customer('telugu@example.com', 'Telugu User')
        cls.other = make_customer('telugupayee@example.com', 'Payee User')
        cls.beneficiary = Beneficiary.objects.create(
            owner=cls.user, name='Ravi',
            account_number=cls.other.accounts.first().account_number,
            linked_account=cls.other.accounts.first(),
        )

    def setUp(self):
        cache.clear()
        self.client = Client()
        self.client.force_login(self.user)

    def command(self, text):
        response = self.client.post(
            '/voice/command/', data=json.dumps({'text': text}),
            content_type='application/json',
        )
        return response, response.json()

    def test_telugu_question_is_answered_in_telugu(self):
        response, data = self.command('నా బ్యాలెన్స్ ఎంత?')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data['intent'], 'CHECK_BALANCE')
        self.assertEqual(data['lang'], 'te')
        self.assertIn('బ్యాలెన్స్', data['message'])
        self.assertIn('25,000.00', data['message'])

    def test_telugu_command_understands_amount_and_beneficiary(self):
        response, data = self.command('రవికి 500 పంపు')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data['intent'], 'TRANSFER_MONEY')
        self.assertTrue('Ravi' in data['message'] or 'రవి' in data['message'])
        self.assertTrue(data.get('requires_otp'))
        # Money is not moved until OTP is confirmed
        self.assertFalse(
            BankTransaction.objects.filter(initiated_by=self.user,
                                           transaction_type='TRANSFER',
                                           status='SUCCESSFUL').exists()
        )

    def test_telugu_payment_multi_turn_and_variations(self):
        # 1. User says payment words without amount or beneficiary
        _, data1 = self.command('పేమెంట్ చేయి')
        self.assertEqual(data1['intent'], 'TRANSFER_MONEY')
        self.assertIn('ఎంత డబ్బులు', data1['message'])

        # 2. User specifies amount
        _, data2 = self.command('500')
        self.assertEqual(data2['intent'], 'TRANSFER_MONEY')
        self.assertIn('ఎవరికి', data2['message'])

        # 3. User specifies beneficiary in Telugu
        _, data3 = self.command('రవికి')
        self.assertEqual(data3['intent'], 'TRANSFER_MONEY')
        self.assertTrue('Ravi' in data3['message'] or 'రవి' in data3['message'])
        self.assertTrue(data3.get('requires_otp'))

        # 4. Direct transfer with source prefix
        _, data4 = self.command('నా అకౌంట్ నుండి రవికి 500 పంపు')
        self.assertEqual(data4['intent'], 'TRANSFER_MONEY')
        self.assertTrue('Ravi' in data4['message'] or 'రవి' in data4['message'])

        # 5. Direct transfer without verb: 'రవికి 500'
        _, data5 = self.command('రవికి 500')
        self.assertEqual(data5['intent'], 'TRANSFER_MONEY')
        self.assertTrue('Ravi' in data5['message'] or 'రవి' in data5['message'])

    def test_telugu_language_switch_replies_in_telugu(self):
        self.client.get('/voice/language/?lang=te')
        response, data = self.command('what is my balance')
        self.assertEqual(data['lang'], 'te')
        self.assertIn('బ్యాలెన్స్', data['message'])

    def test_language_switch_returns_to_the_requested_page(self):
        response = self.client.get(
            '/voice/language/?lang=te&next=/assistant/doubt-center/'
        )
        self.assertRedirects(response, '/assistant/doubt-center/')
        self.assertEqual(self.client.session.get('voice_lang'), 'te')

    def test_voice_page_uses_server_speech_for_telugu(self):
        self.client.get('/voice/language/?lang=te')
        page = self.client.get('/voice/')
        self.assertContains(page, 'data-stt-mode="server"')
        self.assertContains(page, 'data-lang-code="te"')

    def test_english_page_uses_the_browser_recogniser(self):
        page = self.client.get('/voice/')
        self.assertContains(page, 'data-stt-mode="browser"')

    def test_doubt_center_offers_the_language_switcher(self):
        self.client.get('/voice/language/?lang=te')
        page = self.client.get('/assistant/doubt-center/')
        self.assertContains(page, 'data-lang="te-IN"')
        self.assertContains(page, 'తెలుగు')

    def test_conversation_is_remembered_between_commands(self):
        self.command('నా బ్యాలెన్స్ ఎంత?')
        conversations = BankingConversation.objects.filter(user=self.user)
        self.assertTrue(conversations.exists())
        self.assertEqual(conversations.count(), 1)
        self.assertIn('బ్యాలెన్స్', conversations.first().answer)

    def test_previous_turns_are_rendered_on_the_voice_page(self):
        self.command('నా బ్యాలెన్స్ ఎంత?')
        page = self.client.get('/voice/')
        self.assertContains(page, 'నా బ్యాలెన్స్ ఎంత?')

    def test_doubt_center_shows_the_earlier_turns(self):
        self.command('నా బ్యాలెన్స్ ఎంత?')
        page = self.client.get('/assistant/doubt-center/')
        self.assertContains(page, 'నా బ్యాలెన్స్ ఎంత?')


@override_settings(
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
    LLM_API_KEY='',
    LLM_PROVIDER='',
    DISPUTE_MAX_PER_DAY=50,
)
class DisputeChatTests(TestCase):
    """Fraud reports are raised and confirmed through the chat only."""

    @classmethod
    def setUpTestData(cls):
        cls.user = make_customer('dispute@example.com', 'Dispute User')
        cls.sender = make_customer('sender@example.com', 'Sender')
        cls.credit = ledger.credit_account(
            cls.user.accounts.first(), '1000', actor=cls.sender,
            transaction_type=TransactionType.TRANSFER, remarks='Credit from Sender',
        )

    def setUp(self):
        cache.clear()
        self.client = Client()
        self.client.force_login(self.user)
        self.codes = {}
        patcher = patch('telegram_notifications.services.send_dispute_otp',
                        side_effect=self._capture_code)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _capture_code(self, user, dispute, transaction, code, expires_at):
        self.codes[dispute.reference] = code
        return True, ''

    def command(self, text):
        response = self.client.post(
            '/voice/command/', data=json.dumps({'text': text}),
            content_type='application/json',
        )
        return response, response.json()

    def test_fraud_report_asks_for_the_telegram_code(self):
        response, data = self.command(
            f'the transaction {self.credit.reference} is fraudulent, I did not make it'
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data['intent'], 'REPORT_DISPUTE')
        self.assertTrue(data['requires_otp'])
        self.assertIn('dispute', data['data'])
        self.assertEqual(data['data']['otp_kind'], 'dispute')

    def test_the_code_reverses_the_credited_amount(self):
        _, data = self.command(
            f'the transaction {self.credit.reference} is fraudulent, I did not make it'
        )
        dispute_reference = data['data']['dispute']
        code = self._code_for(dispute_reference)

        response, confirmed = self.command(code)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(confirmed['ok'])
        self.assertEqual(confirmed['data']['status'], 'REVERSED')

        account = self.user.accounts.first()
        account.refresh_from_db()
        self.assertEqual(account.balance, Decimal('25000.00'))
        self.credit.refresh_from_db()
        self.assertEqual(self.credit.status, TransactionStatus.REVERSED)

    def test_a_wrong_code_does_not_move_money(self):
        self.command(
            f'the transaction {self.credit.reference} is fraudulent, I did not make it'
        )
        wrong = '000000'
        response, data = self.command(wrong)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(data['ok'])
        account = self.user.accounts.first()
        account.refresh_from_db()
        self.assertEqual(account.balance, Decimal('26000.00'))

    def test_dispute_status_can_be_asked_for(self):
        self.command(
            f'the transaction {self.credit.reference} is fraudulent, I did not make it'
        )
        response, data = self.command('what is my dispute status')
        self.assertEqual(data['intent'], 'CHECK_DISPUTES')
        self.assertIn('DSP-', data['message'])

    def test_doubt_center_routes_a_fraud_report_to_the_action_flow(self):
        response = self.client.post(
            '/assistant/ask/',
            data=json.dumps({
                'question': f'the transaction {self.credit.reference} is fraudulent',
                'lang': 'en',
            }),
            content_type='application/json',
        )
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload['is_action'])
        self.assertEqual(payload['intent'], 'REPORT_DISPUTE')
        self.assertTrue(payload['requires_otp'])

    def test_a_transaction_that_is_not_theirs_cannot_be_disputed(self):
        other = make_customer('stranger@example.com', 'Stranger')
        other_credit = ledger.credit_account(
            other.accounts.first(), '100', actor=self.sender,
            transaction_type=TransactionType.TRANSFER, remarks='Credit',
        )
        response, data = self.command(
            f'the transaction {other_credit.reference} is fraudulent'
        )
        self.assertFalse(data['ok'])
        self.assertFalse(data['requires_otp'])

    def test_the_guided_flow_lists_transactions_then_reasons(self):
        _, data = self.command('I want to report a transaction')
        self.assertEqual(data['intent'], 'REPORT_DISPUTE')
        self.assertTrue(data['options'])
        self.assertEqual(data['options'][0]['kind'], 'dispute')

        _, data = self.command(data['options'][0]['id'])
        self.assertEqual(len(data['options']), 5)
        self.assertEqual(data['options'][0]['id'], 'FRAUD')

        _, data = self.command('1')
        self.assertTrue(data['requires_otp'])
        self.assertEqual(data['data']['otp_kind'], 'dispute')

    def test_the_dispute_status_can_be_read_back(self):
        _, data = self.command(
            f'the transaction {self.credit.reference} is fraudulent, I did not make it'
        )
        dispute_reference = data['data']['dispute']
        _, status = self.command('what is my dispute status')
        self.assertEqual(status['intent'], 'CHECK_DISPUTES')
        self.assertIn(dispute_reference, status['message'])

    def _code_for(self, dispute_reference):
        """The code that was sent to Telegram for this dispute."""
        self.assertIn(dispute_reference, self.codes)
        return self.codes[dispute_reference]


@override_settings(
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
    OTP_HASH_ITERATIONS=2,
    TELEGRAM_MAX_ATTEMPTS=2,
    LLM_API_KEY='',
    LLM_PROVIDER='',
    DEBUG=True,
    OTP_DEBUG_DISPLAY_ON_FAILURE=True,
)
class MultilingualAndHandsFreeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.sender = make_customer('mhf_sender@example.com', 'MHF Sender')
        cls.receiver = make_customer('mhf_rcv@example.com', 'MHF Receiver')
        cls.beneficiary = Beneficiary.objects.create(
            owner=cls.sender, name='Ravi Kumar', nickname='Ravi',
            account_number=cls.receiver.accounts.first().account_number,
            linked_account=cls.receiver.accounts.first(),
        )
        ledger.credit_account(
            cls.sender.accounts.first(), '5000', actor=cls.sender,
            transaction_type=TransactionType.DEPOSIT, remarks='Test balance',
        )

    def setUp(self):
        self.client = Client()
        self.client.force_login(self.sender)

    def test_extract_otp_codes_variants(self):
        self.assertEqual(intent_classifier.extract_otp_codes('123456'), ['123456'])
        self.assertEqual(intent_classifier.extract_otp_codes('123456 654321'), ['123456', '654321'])
        self.assertEqual(intent_classifier.extract_otp_codes('123456 and 654321'), ['123456', '654321'])
        self.assertEqual(intent_classifier.extract_otp_codes('my code is 1 2 3 4 5 6'), ['123456'])
        self.assertEqual(intent_classifier.extract_otp_codes('one two three four five six'), ['123456'])
        self.assertEqual(intent_classifier.extract_otp_codes('एक दो तीन चार पाँच छह'), ['123456'])
        self.assertEqual(intent_classifier.extract_otp_codes('ఒకటి రెండు మూడు నాలుగు ఐదు ఆరు'), ['123456'])

    def test_multilingual_limit_intents(self):
        hi_check = classify('मेरी ट्रांसफर सीमा क्या है?')
        self.assertEqual(hi_check.intent, 'CHECK_TRANSFER_LIMIT')

        te_check = classify('నా ట్రాన్స్‌ఫర్ లిమిట్ ఎంత?')
        self.assertEqual(te_check.intent, 'CHECK_TRANSFER_LIMIT')

    def test_language_switch_ajax_json(self):
        # Switch to Hindi via POST JSON
        res = self.client.post(
            '/voice/language/',
            data=json.dumps({'lang': 'hi'}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data['ok'])
        self.assertEqual(data['lang'], 'hi')
        self.assertEqual(data['bcp47'], 'hi-IN')
        self.assertIn('status_labels', data)
        self.assertIn('suggestions', data)
        self.assertEqual(self.client.session['voice_lang'], 'hi')

        # Switch to Telugu via POST JSON
        res2 = self.client.post(
            '/voice/language/',
            data=json.dumps({'lang': 'te'}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(res2.status_code, 200)
        data2 = res2.json()
        self.assertTrue(data2['ok'])
        self.assertEqual(data2['lang'], 'te')
        self.assertEqual(data2['bcp47'], 'te-IN')
        self.assertEqual(self.client.session['voice_lang'], 'te')

    def test_voice_banking_page_renders_controls(self):
        res = self.client.get('/voice/')
        self.assertEqual(res.status_code, 200)
        content = res.content.decode('utf-8')
        self.assertIn('stageLangSelect', content)
        self.assertIn('handsFreeToggle', content)
        self.assertIn('handsFreeBanner', content)
        self.assertIn('en-IN', content)
        self.assertIn('hi-IN', content)
        self.assertIn('te-IN', content)

    def test_hands_free_spoken_otp_transfer(self):
        # 1. Spoken transfer command
        res, data = self._command('Send 200 to Ravi')
        self.assertTrue(data['ok'])
        self.assertTrue(data['requires_otp'])
        self.assertFalse(data.get('data', {}).get('requires_two_step', False))
        debug_otp = data.get('debug_otp') or data.get('data', {}).get('debug_otp')
        self.assertTrue(debug_otp)

        # 2. Spoken OTP with spaces (simulating hands-free recognition output)
        spaced_otp = ' '.join(list(debug_otp))
        res_confirm, confirm_data = self._command(spaced_otp)
        self.assertTrue(confirm_data['ok'])
        self.assertIn('completed successfully', confirm_data['message'])

    def test_hands_free_two_step_spoken_dual_otp(self):
        # Set limit to 500
        account = self.sender.accounts.first()
        account.per_transaction_limit = Decimal('500.00')
        account.save(update_fields=['per_transaction_limit'])

        # Transfer 800 (exceeds limit)
        res, data = self._command('Send 800 to Ravi')
        self.assertTrue(data['ok'])
        self.assertTrue(data['requires_otp'])
        self.assertTrue(data.get('data', {}).get('requires_two_step'))
        otp1 = data.get('data', {}).get('debug_otp1')
        otp2 = data.get('data', {}).get('debug_otp2')
        self.assertTrue(otp1 and otp2)

        # Spoken dual OTPs together
        spoken_dual = f'{otp1} and {otp2}'
        res_confirm, confirm_data = self._command(spoken_dual)
        self.assertTrue(confirm_data['ok'])
        self.assertIn('completed successfully', confirm_data['message'])

    def _command(self, text):
        response = self.client.post(
            '/voice/command/', data=json.dumps({'text': text}),
            content_type='application/json',
        )
        return response, response.json()

