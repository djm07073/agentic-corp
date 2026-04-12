import json

from agno.tools.slack import SlackTools
from slack_sdk.errors import SlackApiError


class NamedSlackTools(SlackTools):
    """slack tools that post under a custom display name.
    requires the chat:write.customize scope on the bot token.
    """

    def __init__(self, display_name: str, icon_emoji: str = ":robot_face:", **kwargs):
        super().__init__(**kwargs)
        self.display_name = display_name
        self.icon_emoji = icon_emoji

    def send_message(self, channel: str, text: str) -> str:
        """send a message to a Slack channel under the configured display name."""
        try:
            response = self.client.chat_postMessage(
                channel=channel,
                text=text,
                username=self.display_name,
                icon_emoji=self.icon_emoji,
                mrkdwn=self.markdown,
            )
            return json.dumps(response.data)
        except SlackApiError as e:
            return json.dumps({"error": str(e)})

    def send_message_thread(self, channel: str, text: str, thread_ts: str) -> str:
        """reply to a message thread under the configured display name."""
        try:
            response = self.client.chat_postMessage(
                channel=channel,
                text=text,
                thread_ts=thread_ts,
                username=self.display_name,
                icon_emoji=self.icon_emoji,
                mrkdwn=self.markdown,
            )
            return json.dumps(response.data)
        except SlackApiError as e:
            return json.dumps({"error": str(e)})
