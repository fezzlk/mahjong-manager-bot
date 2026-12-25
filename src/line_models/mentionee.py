class Mentionee:
    def __init__(
        self,
        user_id,
        is_self=False,
        index=0,
        length=0,
    ):
        self.user_id = user_id
        self.is_self = is_self
        self.index = index
        self.length = length
