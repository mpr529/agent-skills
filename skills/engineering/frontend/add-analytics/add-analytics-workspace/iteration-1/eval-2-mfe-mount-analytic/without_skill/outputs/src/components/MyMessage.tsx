import React, { useEffect } from "react";
import { FormattedMessage } from "react-intl";
import { trackEvent } from "../analytics";

export const MyMessage: React.FC = () => {
  useEffect(() => {
    trackEvent("MyMessage_mounted");
  }, []);

  return <FormattedMessage defaultMessage="Hello from the example library!" />;
};
